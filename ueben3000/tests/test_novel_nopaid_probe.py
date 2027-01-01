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
class QACounts(unittest.TestCase):
 def test_counts_only_exact_measured_artifact(self):
  from tempfile import TemporaryDirectory
  from unittest.mock import Mock
  from novel_nopaid_probe import qa_counts
  with TemporaryDirectory() as d:
   root=Path(d);e=root/'e';q=root/'q';clip=root/'clip'
   e.write_text(json.dumps({'job':'j','stage':'audio_qa','input_sha':'scope','artifacts':['q','clip']}));clip.write_bytes(b'RIFFnot-real-audio')
   report={'format':'ueben-pcm-qa-1','source_sha':'source','candidate':{'native_job_id':'native'},'checks':[{'part':'S','notes':8,'short_checked':3,'short_flags':[2],'rest_noise_samples':0,'connection_flags':[3],'peak':.5,'sustained_flags':[{'note_index':5,'reason':'silent'},{'note_index':6,'reason':'pitch-or-periodicity'}]}]}
   q.write_text(json.dumps(report));p=Mock();p.stage.return_value={'state':'held','input_sha':'scope'};p.db.execute.return_value.fetchall.return_value=[{'evidence_sha':'e'}];p.artifact.side_effect=lambda h:root/h
   with patch('novel_nopaid_probe.compiled',return_value=({'source_sha':'source','native_job_id':'native'},None)):
    self.assertEqual(qa_counts(p,'j'),{'stems':1,'notes':8,'sustained_silent':1,'sustained_pitch_or_periodicity':1,'short_checked':3,'short_flags':1,'rest_noise_samples':0,'connection_flags':1,'peak_failures':0})
    report['source_sha']='unexpected';q.write_text(json.dumps(report))
    with self.assertRaisesRegex(ValueError,'candidate changed'):qa_counts(p,'j')
if __name__=='__main__':unittest.main()
