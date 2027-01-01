import json,tempfile,unittest
from pathlib import Path
from drive_authorized_inventory import inventory,prove_mapping,mapped_permissions,refresh
from drive_intake import connect,bootstrapped_history
from drive_preview import PDF,FOLDER
from drive_identity import parse_service_account
CFG={'format':'ueben-drive-config-1','folder_id':'synthetic-root-0000','owner_ids':['111111111111','222222222222'],'ownership_filter_approved':True}
POS=['111111111111'];NEG=['333333333333']
def item(ident,name,parent,owners,mime=PDF):
 return {'id':ident,'name':name,'mimeType':mime,'parents':[parent],'owners':[{'permissionId':o} for o in owners],'trashed':False}
class Reader:
 def __init__(self):
  root=CFG['folder_id'];sub='synthetic-sub-0000'
  self.root=root;self.sub=sub;self.calls=[];self.rows={root:[item('synthetic-pdf-0001','A.pdf',root,POS),item(sub,'sub',root,POS,FOLDER)],sub:[item('synthetic-pdf-0002','B.pdf',sub,POS),item('synthetic-pdf-0003','C.pdf',sub,NEG)]}
 def metadata(self,id):self.calls.append(('meta',id));return {'id':id,'mimeType':FOLDER,'trashed':False}
 def children(self,parent,page):self.calls.append(('children',parent,page));return {'files':self.rows[parent][:1],'nextPageToken':'n'} if page is None else {'files':self.rows[parent][1:]}
class Inventory(unittest.TestCase):
 def setUp(self):
  self.t=tempfile.TemporaryDirectory();self.db=connect(Path(self.t.name));bootstrapped_history(self.db,CFG,{'archive':{'eligible_candidates':[]},'published_refresh':[]});self.r=Reader()
  self.api,_=inventory(self.r,CFG['folder_id'])
  self.public=[{**x,'owner_ids':CFG['owner_ids'] if x['owner_ids']==POS else ['333333333333','444444444444']} for x in self.api]
 def tearDown(self):self.db.close();self.t.cleanup()
 def test_full_metadata_mapping_retains_prior_owner_rule(self):
  self.assertIsNone(mapped_permissions(self.db,CFG))
  proof=prove_mapping(self.db,CFG,self.public,self.api);self.assertEqual(proof['permission_ids'],POS);self.assertEqual(proof['positive'],2);self.assertEqual(proof['negative'],1)
  self.assertEqual(mapped_permissions(self.db,CFG),set(POS));n,counts=refresh(self.db,CFG,self.r);self.assertEqual(n,2);self.assertEqual(sum(counts.values()),3)
  self.assertEqual(self.db.execute('SELECT COUNT(*) FROM drive_candidates WHERE active=1').fetchone()[0],2)
  self.assertEqual(prove_mapping(self.db,CFG,self.public,self.api),proof)
 def test_ambiguous_or_excluded_mapping_refused(self):
  bad=[{**x,'owner_ids':POS} if x['owner_ids']==NEG else x for x in self.api]
  with self.assertRaises(ValueError):prove_mapping(self.db,CFG,self.public,bad)
  with self.assertRaises(ValueError):prove_mapping(self.db,CFG,self.public,self.api[:-1])
  self.assertIsNone(mapped_permissions(self.db,CFG))
 def test_changed_folder_or_incomplete_page_refused(self):
  self.r.rows[self.r.sub][1]['parents']=['unrelated-folder']
  with self.assertRaises(ValueError):inventory(self.r,CFG['folder_id'])
 def test_service_identity_only_exact_endpoint(self):
  info={'type':'service_account','client_email':'dedicated@example.iam.gserviceaccount.com','private_key':'-----BEGIN PRIVATE KEY-----\ntest','private_key_id':'a'*40,'token_uri':'https://oauth2.googleapis.com/token'}
  self.assertEqual(parse_service_account(json.dumps(info)),info)
  for change in ({'token_uri':'https://other.invalid/token'},{'subject':'person@example.com'},{'type':'authorized_user'},{'refresh_token':'not allowed'}):
   with self.assertRaises(ValueError):parse_service_account(json.dumps({**info,**change}))
if __name__=='__main__':unittest.main()
