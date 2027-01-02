"""Original synthetic PDF through exact upload receipt; no paid or live calls."""
import tempfile,unittest,hashlib,time
from pathlib import Path
from unittest.mock import patch
from pipeline import Pipeline
from pipeline_intake import attach_rights,encoded,do_source,do_rights
from upload_intake_client import process,receipt_digest,validate,publication_key,schema
from test_pipeline_intake import pdf
from source_register_client import register_for_publication

class Reader:
 origin='https://upload.example.invalid'
 def __init__(self):
  self.raw=pdf('Original technical upload fixture, no music');self.row={'format':'ueben-member-upload-receipt-1','source_sha':hashlib.sha256(self.raw).hexdigest(),'filename':'original fixture.pdf','bytes':len(self.raw),'created':1,'origin':'authenticated-member-upload','queue_capability':'b'*64};self.row['receipt_sha']=receipt_digest(self.row);self.reads=0;self.acks=0;self.lost=False;self.done=False;self.fail=False
 def list(self):return [] if self.done else [self.row]
 def read(self,row):self.reads+=1;return b'corrupt' if self.fail else self.raw
 def ack(self,row,job):self.acks+=1;self.done=True
 def lose_ack(self,row,job):self.acks+=1;self.done=True;raise RuntimeError('lost ack')

class Intake(unittest.TestCase):
 def setUp(self):self.tmp=tempfile.TemporaryDirectory();self.p=Pipeline(Path(self.tmp.name)/'ledger');self.reader=Reader();self.profile='a'*64
 def tearDown(self):self.p.close();self.tmp.cleanup()
 def run_intake(self,allow=False):return process(self.p,self.reader,self.profile,allow_acquire=allow)
 def test_dry_run_and_exact_source_once(self):
  self.assertEqual(self.run_intake()['planned'],1);self.assertEqual(self.reader.reads,0);r=self.run_intake(True);self.assertEqual(r['acquired'],1);self.assertEqual(r['acknowledged'],1);self.assertEqual(self.run_intake(True)['acquired'],0);self.assertEqual(self.reader.reads,1);j=self.p.db.execute('SELECT id FROM pipeline_jobs').fetchone()[0];self.assertEqual(self.p.stage(j,'rights')['state'],'pending');self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM pipeline_rights').fetchone()[0],0)
 def test_lost_ack_reconciles_without_redownload(self):
  with patch.object(self.reader,'ack',side_effect=self.reader.lose_ack):self.assertEqual(self.run_intake(True)['ack_pending'],1)
  self.assertEqual(self.run_intake(True)['acknowledged'],1);self.assertEqual(self.reader.reads,1);self.assertEqual(self.reader.acks,2)
 def test_quota_and_hold_bad_source(self):
  self.reader.fail=True;self.assertEqual(self.run_intake(True)['held'],1);self.assertEqual(self.run_intake(True)['planned'],0);self.assertEqual(self.reader.reads,1);self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM pipeline_jobs').fetchone()[0],0)
 def test_existing_queue_key_only_after_separate_rights(self):
  self.run_intake(True);j=self.p.db.execute('SELECT id FROM pipeline_jobs').fetchone()[0];row=self.reader.row
  class Reg:
   url=Reader.origin+'/source-register'
   def upload(*args):raise AssertionError('Do not re-register an exact existing upload')
  with self.assertRaises(ValueError):register_for_publication(self.p,j,row['filename'],Reg())
  do_source(self.p,self.p.claim(stages=['source']));rights={'private_render_permission':True,'allow_remote_transcription':False,'distribution_permission':False};e=self.p.put_artifact(encoded({'format':'ueben-permission-evidence-1','source_sha':row['source_sha'],**rights}));rh=self.p.put_artifact(encoded({'format':'ueben-rights-1','source_sha':row['source_sha'],**rights,'permission_evidence_sha':e}));attach_rights(self.p,j,rh);do_rights(self.p,self.p.claim(stages=['rights']));
  with self.assertRaises(ValueError):register_for_publication(self.p,j,row['filename'],Reg())
  # The pure exact capability lookup can be tested independently. The public
  # Publisher adapter always checks the separate rights and preview first.
  self.assertEqual(publication_key(self.p,j,row['source_sha'],row['filename'],Reg.url),row['queue_capability']);self.assertIsNone(publication_key(self.p,j,row['source_sha'],row['filename'],'https://other.invalid/source-register'))
 def test_bad_receipt_digest(self):
  self.reader.row['filename']='different.pdf'
  with self.assertRaises(ValueError):self.run_intake(True)
  self.assertEqual(self.reader.reads,0)
 def test_pending_jobs_consume_slots(self):
  self.p.register('c'*64,self.profile,published_refresh=True);self.p.register('d'*64,self.profile);self.assertEqual(self.run_intake(True)['planned'],0);self.assertEqual(self.reader.reads,0)
