import json,secrets,unittest
from cryptography.hazmat.primitives.asymmetric import rsa
from cryptography.hazmat.primitives import serialization
from stage_services import parse,ORIGIN,ROLES
class StableStage(unittest.TestCase):
 def setUp(self):
  key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
  self.data={'format':'ueben-stage-services-1','origin':ORIGIN,'sites_dispatch':'fixture-service-only','dot_review_public_pem':key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo).decode(),**{k:secrets.token_hex(32) for k in ROLES}}
 def test_exact_stable_roles(self):
  self.assertEqual(parse(json.dumps(self.data)),self.data)
  self.data['file_ids']=['never-in-a-secret']
  with self.assertRaises(ValueError):parse(json.dumps(self.data))
 def test_no_role_reuse(self):
  self.data['review_worker']=self.data['history_receiver']
  with self.assertRaises(ValueError):parse(json.dumps(self.data))
if __name__=='__main__':unittest.main()
