import os,sys,json,tempfile,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from drive_intake import config,connect,apply,bootstrapped_history
class Intake(unittest.TestCase):
 def test_private_explicit_config_required(self):
  raw={'format':'ueben-drive-config-1','folder_id':'folder0000000','owner_ids':['123456789012345'],'ownership_filter_approved':False}
  with self.assertRaises(ValueError):config(json.dumps(raw))
  raw['ownership_filter_approved']=True;self.assertEqual(config(json.dumps(raw)),raw)
 def test_bootstrap_persisted_separately_and_cannot_reseed(self):
  with tempfile.TemporaryDirectory() as d:
   db=connect(Path(d));j=config(json.dumps({'format':'ueben-drive-config-1','folder_id':'folder0000000','owner_ids':['123456789012345'],'ownership_filter_approved':True}))
   seed={'archive':{'eligible_candidates':[]},'published_refresh':[]}
   with self.assertRaises(ValueError):bootstrapped_history(db,j)
   self.assertEqual(bootstrapped_history(db,j,seed),seed)
   self.assertEqual(bootstrapped_history(db,j),seed)
   with self.assertRaises(ValueError):bootstrapped_history(db,j,seed)
   with self.assertRaises(ValueError):bootstrapped_history(db,{**j,'folder_id':'folder0000001'})
   db.close()
 def test_preserve_history_and_hold_excluded(self):
  with tempfile.TemporaryDirectory() as d:
   db=connect(Path(d));r={'file_id':'file00000001','filename':'A.pdf','parent_id':'root00000001','mime':'application/pdf','status':'provisional eligible: owner proxy, content and rights not yet checked'}
   self.assertEqual(sum(apply(db,[r]).values()),1)
   self.assertEqual(db.execute('SELECT active,score_sha256,content_reviewed FROM drive_candidates').fetchone(),(1,None,0))
   with db:db.execute("UPDATE drive_candidates SET score_sha256='private-test',content_reviewed=1")
   apply(db,[{**r,'status':'excluded: other or unknown owner'}])
   self.assertEqual(db.execute('SELECT active,score_sha256,content_reviewed FROM drive_candidates').fetchone(),(0,'private-test',1))
   apply(db,[]);self.assertEqual(db.execute('SELECT count(*) FROM drive_candidates').fetchone()[0],1)
   db.close()
if __name__=='__main__':unittest.main()
