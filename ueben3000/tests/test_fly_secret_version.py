import json,unittest
from fly_history_receive_orchestrate import provision_version

stage=json.dumps({'format':'ueben-stage-services-1','origin':'https://ueben3000-publish-staging.stirringjade16.chatgpt.site','sites_dispatch':'test','dot_review_public_pem':'-----BEGIN PUBLIC KEY-----\nfixture','history_receiver':'1'*64,'review_worker':'2'*64,'preview_write':'3'*64,'preview_read':'4'*64})
drive=json.dumps({'format':'ueben-drive-config-1','folder_id':'A'*33,'owner_ids':['1'*20],'ownership_filter_approved':True})
rows=[{'name':'UEBEN_STAGE_SERVICES','digest':'fixture1'},{'name':'UEBEN_DRIVE_CONFIG','digest':'fixture2'}]

class Secrets(unittest.TestCase):
 def test_exact_version_and_single_write(self):
  calls=[]
  def api(method,path,payload=None):
   calls.append((method,path))
   if path=='/secrets' and method=='GET':return {'secrets':[]}
   if method=='POST':
    self.assertEqual(set(payload['values']),{r['name'] for r in rows})
    return {'version':42,'secrets':rows}
   self.assertEqual(path,'/secrets?min_version=42');return {'secrets':rows}
  self.assertEqual(provision_version(api,stage,drive),42)
  self.assertEqual(calls,[('GET','/secrets'),('POST','/secrets'),('GET','/secrets?min_version=42')])
 def test_existing_or_lost_reply_no_rewrite(self):
  calls=[]
  def existing(method,path,payload=None):
   calls.append(method);return {'secrets':[{'name':'UNRELATED','digest':'abc'}]}
  with self.assertRaises(RuntimeError):provision_version(existing,stage,drive)
  self.assertEqual(calls,['GET'])
  calls=[]
  def missing(method,path,payload=None):
   calls.append(method);return {'secrets':[]}
  with self.assertRaises(RuntimeError):provision_version(missing,stage,drive)
  self.assertEqual(calls,['GET','POST'])

if __name__=='__main__':unittest.main()
