import hashlib,json,tempfile,unittest
from pathlib import Path
from pipeline import Pipeline
from drive_intake import connect
from drive_source import acquire
from test_pipeline_intake import pdf
from test_history_bootstrap import CONFIG
class DriveSource(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.p=Pipeline(self.root/'pipeline');self.db=connect(self.root/'drive');self.ident='synthetic-file-id-123';self.raw=pdf('Original authorized technical fixture, no music');self.db.execute('INSERT INTO drive_candidates(file_id,filename,parent_id,classification,active,first_seen,last_seen) VALUES(?,?,?,?,1,0,0)',(self.ident,'original.pdf','synthetic-folder-123','provisional eligible: owner proxy'));self.db.commit();self.meta={'id':self.ident,'name':'original.pdf','mimeType':'application/pdf','parents':['synthetic-folder-123'],'owners':[{'permissionId':'123456789012'}],'version':'1','md5Checksum':hashlib.md5(self.raw,usedforsecurity=False).hexdigest(),'size':str(len(self.raw)),'trashed':False,'capabilities':{'canDownload':True}};self.calls=[]
 def tearDown(self):self.p.close();self.db.close();self.temp.cleanup()
 def run_acquire(self,reader):return acquire(self.p,self.db,CONFIG,reader,self.ident,'a'*64,authorized_source=True)
 def reader(self,after=None,raw=None):
  case=self
  class R:
   def metadata(_self,i):case.calls.append('meta');return case.meta if case.calls.count('meta')==1 or after is None else after
   def media(_self,i):case.calls.append('media');return case.raw if raw is None else raw
  return R()
 def test_exact_authorized_source_without_rights_inference(self):
  job,_=self.run_acquire(self.reader());self.assertEqual(self.calls,['meta','media','meta']);self.assertEqual(self.db.execute('SELECT content_reviewed FROM drive_candidates').fetchone()[0],0);self.assertEqual(self.p.stage(job,'rights')['state'],'pending');self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM pipeline_rights').fetchone()[0],0)
 def test_owner_excluded_before_download(self):
  self.meta['owners']=[{'permissionId':'99999999999'}]
  with self.assertRaises(ValueError):self.run_acquire(self.reader())
  self.assertEqual(self.calls,['meta'])
 def test_changed_version_no_admission(self):
  with self.assertRaises(ValueError):self.run_acquire(self.reader(after={**self.meta,'version':'2'}))
  self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM pipeline_jobs').fetchone()[0],0)
 def test_inactive_no_network_and_requires_authorized_scope(self):
  self.db.execute('UPDATE drive_candidates SET active=0');self.db.commit()
  with self.assertRaises(ValueError):self.run_acquire(self.reader())
  self.assertFalse(self.calls)
if __name__=='__main__':unittest.main()
