import json,unittest
from fly_drive_authorized_orchestrate import provision,PRIOR,NEW
RAW=json.dumps(dict(type='service_account',token_uri='https://oauth2.googleapis.com/token',client_email='test@sample.iam.gserviceaccount.com',private_key='-----BEGIN PRIVATE KEY-----\nfixture',private_key_id='a'*40))
def rows(d):return {'secrets':[{'name':k,'digest':v} for k,v in d.items()]}
BEFORE={k:'prior-'+k for k in PRIOR}
class Tests(unittest.TestCase):
 def run_case(self,initial,write,observed):
  calls=[]
  def api(method,path,payload=None):
   calls.append((method,path,payload))
   if len(calls)==1:return initial
   if len(calls)==2:return write
   return observed
  return api,calls
 def test_exact_incremental(self):
  api,calls=self.run_case(rows(BEFORE),{**rows({NEW:'new'}),'version':9},rows({**BEFORE,NEW:'new'}))
  self.assertEqual(provision(api,RAW),9)
  self.assertEqual(set(calls[1][2]['values']),{NEW})
  self.assertEqual(calls[2][1],'/secrets?min_version=9')
 def test_existing_new_key_blocks_write(self):
  api,calls=self.run_case(rows({**BEFORE,NEW:'already'}),{}, {})
  with self.assertRaises(RuntimeError):provision(api,RAW)
  self.assertEqual(len(calls),1)
 def test_unchanged_prior_required(self):
  api,calls=self.run_case(rows(BEFORE),{**rows({NEW:'new'}),'version':9},rows({**{k:'changed' for k in PRIOR},NEW:'new'}))
  with self.assertRaises(RuntimeError):provision(api,RAW)
  self.assertEqual(len(calls),3)
 def test_missing_version_never_retry(self):
  api,calls=self.run_case(rows(BEFORE),rows({NEW:'new'}),rows({**BEFORE,NEW:'new'}))
  with self.assertRaises(RuntimeError):provision(api,RAW)
  self.assertEqual(len(calls),2)
if __name__=='__main__':unittest.main()
