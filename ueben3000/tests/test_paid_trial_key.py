import unittest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from paid_trial_key import encode_key,decode_key
class Credential(unittest.TestCase):
 def test_nonce_and_recipient_binding(self):
  k=rsa.generate_private_key(public_exponent=65537,key_size=3072);pub=k.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo);priv=k.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
  key='fixture-key-'+'x'*180;nonce='a'*32;cipher=encode_key(key,nonce,pub)
  self.assertNotIn(key.encode(),cipher);self.assertEqual(decode_key(cipher,nonce,priv),key)
  with self.assertRaises(ValueError):decode_key(cipher,'b'*32,priv)
  with self.assertRaises(ValueError):encode_key('not a key',nonce,pub)
