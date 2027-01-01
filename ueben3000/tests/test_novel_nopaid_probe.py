import contextlib,json,unittest,time
from pathlib import Path
from unittest.mock import patch
from pipeline_notation import do_transcribe,dependency
from novel_nopaid_probe import run_trial,budget_snapshot,native_snapshot
import worker
import test_pipeline_notation as fixture

class NoPaidTrial(unittest.TestCase):
 def setUp(self):
  self.f=fixture.NotationPipeline('test_localizes_only_disagreement_and_keeps_draft_unverified');self.f.setUp();self.p=self.f.p
  self.root=self.f.root/'native';self.root.mkdir()
  with contextlib.closing(worker.connect(self.root)) as db:
   with db:db.execute("INSERT INTO jobs(id,source_sha,title,payload,state,created,updated) VALUES(?,?,?,?,?,?,?)",('f'*64,'e'*64,'Unrelated fixture',b'{}','Approved',time.time(),time.time()))
  do_transcribe(self.p,self.f.claim,self.f.provider('journal',disagree=False))
 def tearDown(self):self.f.tearDown()
 def test_verify_hold_no_paid_provider_or_unrelated_queue_changes(self):
  p=self.p;j=self.f.job;before=budget_snapshot(p);other,trial=native_snapshot(self.root,self.f.sha)
  cfg={'dot_review_public_pem':'test-only'}
  with patch('stage_executor.sync_worker',return_value={'offered':0,'consumed':0}):
   result=run_trial(self.root,p,None,cfg,b'test',enable_preview=False)
  self.assertEqual(result['states']['verify'],'held');self.assertEqual(result['states']['publish'],'pending');self.assertTrue(result['native_queue_unchanged'])
  self.assertEqual(budget_snapshot(p),before);self.assertEqual(native_snapshot(self.root,self.f.sha),(other,trial))
  self.assertFalse(result['preview_enabled']);self.assertEqual(result['unsettled'],0)
 def test_detects_any_budget_mutation(self):
  def bad(*a,**kw):
   self.p.db.execute('UPDATE api_budget SET monthly_micros=monthly_micros+1')
   return {}
  cfg={'dot_review_public_pem':'test-only'}
  with patch('novel_nopaid_probe.tick',side_effect=bad),self.assertRaisesRegex(ValueError,'Paid ledger or cap changed'):
   run_trial(self.root,self.p,None,cfg,b'test')
 def test_enable_exact_private_preview_origin(self):
  from stage_services import ORIGIN
  cfg={'dot_review_public_pem':'test-only','origin':ORIGIN,'preview_write':'1'*64,'preview_read':'2'*64,'sites_dispatch':'3'*64}
  with patch.dict('os.environ',{},clear=True),patch('stage_executor.sync_worker',return_value={'offered':0,'consumed':0}):
   result=run_trial(self.root,self.p,None,cfg,b'test',enable_preview=True)
  self.assertTrue(result['preview_enabled']);self.assertEqual(result['states']['verify'],'held');self.assertEqual(result['states']['publish'],'pending')
if __name__=='__main__':unittest.main()
