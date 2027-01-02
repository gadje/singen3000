"""Cryptographic proof with ephemeral original technical fixture keys only."""
import base64,copy,tempfile,unittest
from pathlib import Path
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from pipeline import Pipeline,digest
from review_client import exact_offer
from review_exchange import decrypt,evidence_packet,encode
from review_recovery import fingerprint,challenge,renewal_challenge,prepare,acknowledge,sha
from test_review_exchange import make_review,keypair
class Relay:
 def __init__(self,id,original):
  self.r={'id':id,'evidence_sha':sha(original),'correction_sha':None,'state':'pending'}
 def request(self,action,id):
  assert action=='status' and id==self.r['id'];return self.r.copy()
class Recovery(unittest.TestCase):
 @classmethod
 def setUpClass(cls):
  cls.old_priv,cls.old_pub=keypair();cls.new_priv,cls.new_pub=keypair()
  cls.owner=ed25519.Ed25519PrivateKey.generate();cls.owner_pub=cls.owner.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo);cls.owner_sha=fingerprint(cls.owner.public_key())
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.p=Pipeline(Path(self.temp.name));self.id,self.job=make_review(self.p)
  self.old=exact_offer(self.p,self.id,self.old_pub);self.p.acknowledge_review(self.id,digest({'id':self.id,'sha':sha(self.old)}));self.relay=Relay(self.id,self.old);self.deployment='1'*64;self.at=1000
 def tearDown(self):self.p.close();self.temp.cleanup()
 def signed(self,body=None):
  if body is None:body=challenge(self.p,self.id,self.new_pub,self.deployment,at=self.at,nonce='2'*64)
  return {'body':body,'signature':base64.b64encode(self.owner.sign(encode(body))).decode()}
 def prep(self,auth,**kwargs):
  return prepare(self.p,self.relay,auth,kwargs.pop('public',self.new_pub),self.owner_pub,kwargs.pop('owner_sha',self.owner_sha),kwargs.pop('deployment',self.deployment),at=kwargs.pop('at',self.at),recovery_relay=kwargs.pop('recovery_relay',None))
 def receipt(self,a,h,au):
  b=a['body'];return {'id':self.id,'version':b['version'],'authorization_sha':au,'envelope_sha':h,'original_envelope_sha':b['original_envelope_sha'],'recipient_sha':b['replacement_recipient_sha'],'previous_sha':b['previous_envelope_sha']}
 def test_exact_reencrypt_same_evidence_original_and_hold_unchanged(self):
  a=self.signed();raw,h,au=self.prep(a);self.assertEqual(decrypt(self.id,'evidence',raw,self.new_priv),evidence_packet(self.p,self.id));self.assertEqual(decrypt(self.id,'evidence',self.old,self.old_priv),evidence_packet(self.p,self.id));self.assertNotEqual(raw,self.old)
  with self.assertRaises(ValueError):decrypt(self.id,'evidence',raw,self.old_priv)
  self.assertEqual(self.p.artifact(sha(self.old)).read_bytes(),self.old);self.assertEqual(self.p.stage(self.job,'source')['state'],'held')
  self.p.close();self.p=Pipeline(Path(self.temp.name));self.assertEqual(self.prep(a,at=99999),(raw,h,au))
  r=self.receipt(a,h,au);self.assertEqual(acknowledge(self.p,a,r),acknowledge(self.p,a,r));self.assertEqual(self.p.stage(self.job,'source')['state'],'held')
 def test_forged_wrong_recipient_scope_and_replay_rejected(self):
  a=self.signed();b=copy.deepcopy(a);b['body']['source_sha']='0'*64
  with self.assertRaises(ValueError):self.prep(b)
  with self.assertRaises(ValueError):self.prep(self.signed(b['body']))
  with self.assertRaises(ValueError):self.prep(a,public=self.old_pub)
  with self.assertRaises(ValueError):self.prep(a,owner_sha='9'*64)
  with self.assertRaises(ValueError):self.prep(a,deployment='9'*64)
  with self.assertRaises(ValueError):self.prep(a,at=99999)
  self.assertIsNone(self.p.db.execute("SELECT 1 FROM sqlite_master WHERE name='review_reissues'").fetchone())
 def test_new_version_only_after_exact_receipt_and_distinct_parent(self):
  a=self.signed();raw,h,au=self.prep(a)
  with self.assertRaises(ValueError):self.signed()
  bad=self.receipt(a,h,au);bad['envelope_sha']='3'*64
  with self.assertRaises(ValueError):acknowledge(self.p,a,bad)
  acknowledge(self.p,a,self.receipt(a,h,au));b=self.signed();self.assertEqual(b['body']['version'],2);self.assertEqual(b['body']['previous_envelope_sha'],h);raw2,h2,_=self.prep(b);self.assertNotEqual(h2,h);self.assertEqual(self.p.artifact(h).read_bytes(),raw)
 def test_remote_corrected_or_mismatched_review_cannot_reissue(self):
  a=self.signed();self.relay.r['state']='corrected';self.relay.r['correction_sha']='3'*64
  with self.assertRaises(ValueError):self.prep(a)
  self.relay.r.update(state='pending',correction_sha=None,evidence_sha='4'*64)
  with self.assertRaises(ValueError):self.prep(a)
 def test_conflicting_second_signed_authorization_cannot_replace(self):
  a=self.signed();raw,h,au=self.prep(a);b=copy.deepcopy(a['body']);b['nonce']='3'*64
  with self.assertRaises(ValueError):self.prep(self.signed(b))
  self.assertEqual(self.prep(a),(raw,h,au))
 def test_expired_unoffered_authorization_can_be_renewed_without_new_ciphertext(self):
  class RecoveryStatus:
   def request(self,*args):return None
  a=self.signed();raw,h,au=self.prep(a);rr=RecoveryStatus();at=5000
  b=self.signed(renewal_challenge(self.p,rr,self.id,1,self.deployment,at=at,nonce='4'*64))
  raw2,h2,au2=self.prep(b,at=at,recovery_relay=rr);self.assertEqual((raw2,h2),(raw,h));self.assertNotEqual(au2,au)
  self.assertEqual(self.p.artifact(au).read_bytes(),encode(a))
  r=self.receipt(b,h2,au2);acknowledge(self.p,b,r);self.assertEqual(self.p.stage(self.job,'source')['state'],'held')
 def test_renewal_refuses_ambiguous_remote_or_changed_recipient(self):
  class RemoteStatus:
   def request(self,*args):return {'already':'committed'}
  a=self.signed();self.prep(a)
  with self.assertRaises(ValueError):renewal_challenge(self.p,RemoteStatus(),self.id,1,self.deployment,at=5000,nonce='4'*64)
if __name__=='__main__':unittest.main()
