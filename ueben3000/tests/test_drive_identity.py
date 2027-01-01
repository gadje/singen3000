"""Google-auth integration test, using ephemeral original test key/no network."""
import base64,json,unittest
from unittest.mock import patch
from urllib.parse import parse_qs
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from drive_identity import DriveIdentity,SCOPE,TOKEN_URI
try:
 import google.auth,requests
except ImportError:google=None

@unittest.skipIf(google is None,'Install pinned google-auth to run real library test')
class Identity(unittest.TestCase):
 def test_only_readonly_jwt_and_cached_token(self):
  key=rsa.generate_private_key(public_exponent=65537,key_size=2048)
  pem=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption()).decode()
  data={'type':'service_account','client_email':'dedicated@example.iam.gserviceaccount.com','private_key':pem,'private_key_id':'a'*40,'token_uri':TOKEN_URI,'project_id':'synthetic-project'}
  auth=DriveIdentity(json.dumps(data));calls=[]
  def reply(session,method,url,*args,**kwargs):
   calls.append((method,url));self.assertEqual(url,TOKEN_URI);self.assertEqual(method.upper(),'POST');self.assertFalse(kwargs.get('allow_redirects',True))
   fields=parse_qs(kwargs['data'].decode() if isinstance(kwargs['data'],bytes) else kwargs['data'])
   self.assertEqual(fields['grant_type'],['urn:ietf:params:oauth:grant-type:jwt-bearer'])
   payload=fields['assertion'][0].split('.')[1];claims=json.loads(base64.urlsafe_b64decode(payload+'='*((-len(payload))%4)))
   self.assertEqual(claims['scope'],SCOPE);self.assertEqual(claims['iss'],data['client_email']);self.assertEqual(claims['aud'],TOKEN_URI);self.assertNotIn('sub',claims)
   resp=requests.Response();resp.status_code=200;resp._content=b'{"access_token":"original-fixture-token","expires_in":3600,"token_type":"Bearer"}';resp.url=url;return resp
  try:
   with patch.object(requests.Session,'request',reply):
    self.assertEqual(auth.token(),'original-fixture-token');self.assertEqual(auth.token(),'original-fixture-token')
   self.assertEqual(len(calls),1)
  finally:auth.close()
if __name__=='__main__':unittest.main()
