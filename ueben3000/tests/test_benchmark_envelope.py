import base64
import unittest
from cryptography.exceptions import InvalidTag
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from benchmark_envelope import encrypt,decrypt

class TestEnvelope(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
        cls.priv=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
        cls.pub=key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
    def test_roundtrip(self):
        raw=b"private benchmark receipt"
        v=encrypt(raw,self.pub)
        self.assertEqual(decrypt(v,self.priv),raw)
        self.assertNotIn(raw.decode(),str(v))
    def test_tamper(self):
        v=encrypt(b"private",self.pub)
        c=bytearray(base64.b64decode(v["ciphertext"]));c[-1]^=1
        v["ciphertext"]=base64.b64encode(c).decode()
        with self.assertRaises(InvalidTag):decrypt(v,self.priv)

if __name__=="__main__":unittest.main()
