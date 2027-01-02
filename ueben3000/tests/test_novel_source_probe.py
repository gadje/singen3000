import json,unittest
from unittest.mock import patch
from test_drive_source import DriveSource
from test_history_bootstrap import CONFIG
from fly_novel_source_probe import select_and_admit
from drive_intake import config, fingerprint
class Novel(unittest.TestCase):
 def setUp(self):
  self.f=DriveSource('test_exact_authorized_source_without_rights_inference');self.f.setUp()
  f=self.f;p=f.p;db=f.db
  db.execute('INSERT INTO drive_processing(file_id,state,updated) VALUES (?,\'Pending content verification\',0)',(f.ident,))
  db.execute('CREATE TABLE drive_owner_mapping(singleton INTEGER PRIMARY KEY,proof TEXT)')
  db.execute('INSERT INTO drive_owner_mapping VALUES(1,?)',(json.dumps({'format':'ueben-drive-owner-permission-map-1','config_sha':fingerprint(config(CONFIG)),'permission_ids':['123456789012'],'positive':2,'negative':1}),))
  db.commit()
 def tearDown(self):self.f.tearDown()
 def test_isolated_admission_and_resume_does_not_repeat_download(self):
  f=self.f
  with patch('fly_novel_source_probe.refresh',return_value=(1,{})):
   j,new=select_and_admit(f.p,f.db,CONFIG,f.reader());self.assertTrue(new)
   same,new=select_and_admit(f.p,f.db,CONFIG,f.reader());self.assertEqual(j,same);self.assertFalse(new)
   self.assertEqual(f.calls.count('media'),1)
   self.assertEqual(f.p.stage(j,'rights')['state'],'pending')
 def test_owner_proof_required_before_network(self):
  f=self.f;f.db.execute('DELETE FROM drive_owner_mapping');f.db.commit()
  with self.assertRaises(ValueError):select_and_admit(f.p,f.db,CONFIG,f.reader())
  self.assertEqual(f.calls,[])
 def test_changed_version_holds_exact_trial(self):
  f=self.f
  with patch('fly_novel_source_probe.refresh',return_value=(1,{})):
   j,_=select_and_admit(f.p,f.db,CONFIG,f.reader());f.meta['version']='2'
   with self.assertRaises(ValueError):select_and_admit(f.p,f.db,CONFIG,f.reader())
   self.assertEqual(f.calls.count('media'),1)
if __name__=='__main__':unittest.main()
