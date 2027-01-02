import json
import tempfile
import unittest
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.exceptions import InvalidTag
from pipeline import Pipeline
from review_exchange import encrypt,decrypt,evidence_packet,verify_evidence,correction_packet,apply_correction
from review_client import exact_offer

def keypair():
    k=rsa.generate_private_key(public_exponent=65537,key_size=3072)
    return (k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()),
            k.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo))
def make_review(p):
    job=p.register("a"*64,"b"*64)[0]
    c=p.claim(stages=["source"])
    h=p.put_artifact(b"Original non-musical technical fixture")
    e=p.put_artifact(json.dumps({"format":"ueben-review-evidence-1","job":job,"stage":c["stage"],
         "input_sha":c["input_sha"],"artifacts":[h],"reason":"test ambiguity"}).encode())
    return p.hold(job,c["stage"],c["token"],e),job
class Exchange(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.priv,cls.pub=keypair()
    def setUp(self):
        self.temp=tempfile.TemporaryDirectory()
        self.p=Pipeline(Path(self.temp.name))
        self.id,self.job=make_review(self.p)
    def tearDown(self):
        self.p.close();self.temp.cleanup()
    def test_exact_offer_and_scope(self):
        raw=exact_offer(self.p,self.id,self.pub)
        self.p.close();self.p=Pipeline(Path(self.temp.name))
        self.assertEqual(raw,exact_offer(self.p,self.id,self.pub))
        packet=decrypt(self.id,"evidence",raw,self.priv)
        e,objects=verify_evidence(self.id,packet)
        self.assertEqual(e["job"],self.job)
        self.assertIn(b"Original non-musical technical fixture",objects.values())
        with self.assertRaises(ValueError):decrypt(self.id,"correction",raw,self.priv)
        with self.assertRaises(ValueError):decrypt("c"*64,"evidence",raw,self.priv)
        wrong=json.loads(raw)
        wrong["ciphertext"]="A"+wrong["ciphertext"][1:] if wrong["ciphertext"][0]!="A" else "B"+wrong["ciphertext"][1:]
        with self.assertRaises(InvalidTag):decrypt(self.id,"evidence",json.dumps(wrong).encode(),self.priv)
    def test_correction_idempotency_no_approval(self):
        e=evidence_packet(self.p,self.id)
        packet=correction_packet(self.id,e["evidence_sha"],e["input_sha"],b"corrected fixture")
        raw=encrypt(self.id,"correction",packet,self.pub)
        self.assertEqual(apply_correction(self.p,self.id,decrypt(self.id,"correction",raw,self.priv)),packet["correction_sha"])
        self.assertEqual(apply_correction(self.p,self.id,packet),packet["correction_sha"])
        self.assertEqual(self.p.stage(self.job,"source")["state"],"pending")
        conflicting=correction_packet(self.id,e["evidence_sha"],e["input_sha"],b"different")
        with self.assertRaises(ValueError):apply_correction(self.p,self.id,conflicting)
if __name__=="__main__":unittest.main()
