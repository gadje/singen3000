"""Technical source fixtures only; no real user score, network, or provider."""
import unittest
from unittest.mock import patch
from ingress_controller import run,run_locked
from worker import exclusive
from test_scheduled_intake import Scheduled
from test_upload_intake_client import Reader
from test_history_bootstrap import CONFIG
from pipeline_runner import Runner

class CombinedIngress(unittest.TestCase):
 def setUp(self):
  self.s=Scheduled('test_default_no_network_or_state_mutation');self.s.setUp();self.p=self.s.p;self.f=self.s.f;self.reader=Reader()
 def tearDown(self):self.s.tearDown()
 def start(self,allow=False):
  return run(self.f.root,self.p,self.s.db,CONFIG,self.f.reader(),self.reader,self.s.profile,allow_acquire=allow)
 def test_plan_upload_then_drive_no_bytes(self):
  r=self.start();self.assertEqual(r['slots_at_start'],2);self.assertEqual((r['upload']['planned'],r['drive']['planned']),(1,1));self.assertEqual(self.reader.reads,0);self.assertEqual(self.f.calls,[]);self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM pipeline_jobs').fetchone()[0],0)
 def test_priority_refresh_then_upload_pass_keeps_drive_pending(self):
  self.p.register('b'*64,self.s.profile,published_refresh=True);r=self.start(True);self.assertEqual((r['upload']['acquired'],r['drive']['acquired']),(1,0));self.assertEqual(self.reader.reads,1);self.assertEqual(self.f.calls,[]);self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM pipeline_rights').fetchone()[0],0)
  first=self.p.claim(stages=['source'],scheduled=True);self.assertEqual(self.p.db.execute('SELECT priority FROM pipeline_jobs WHERE id=?',(first['job'],)).fetchone()[0],0)
 def test_both_sources_exactly_once_and_rights_remain_pending(self):
  r=self.start(True);self.assertEqual((r['upload']['acquired'],r['drive']['acquired']),(1,1));self.assertEqual(self.start(True)['slots_at_start'],0);self.assertEqual(self.reader.reads,1);self.assertEqual(self.f.calls,['meta','media','meta'])
  worker=Runner(self.p,self.f.root)
  # Each source can be checked/held without authorizing any other effect.
  states=[worker.run_one({'source','rights'})['state'] for _ in range(4)]
  self.assertEqual(states.count('done'),2);self.assertEqual(states.count('held'),2)
  self.assertIsNone(worker.run_one({'source','rights'}));self.assertEqual(self.p.db.execute('SELECT COUNT(DISTINCT source_sha) FROM pipeline_admissions').fetchone()[0],2);self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM pipeline_rights').fetchone()[0],0)
 def test_upload_unavailable_does_not_skip_priority(self):
  with patch.object(self.reader,'list',side_effect=RuntimeError('sensitive error')):r=self.start(True)
  self.assertEqual(r['upload_status'],'unavailable:RuntimeError');self.assertEqual(r['drive_status'],'deferred_unknown_upload_priority');self.assertTrue(r['existing_stages_may_continue']);self.assertEqual(self.f.calls,[]);self.assertNotIn('sensitive',str(r))
 def test_drive_unavailable_preserves_exact_upload(self):
  self.s.db.execute('DELETE FROM drive_owner_mapping');self.s.db.commit();r=self.start(True)
  self.assertEqual(r['upload']['acquired'],1);self.assertEqual(r['drive_status'],'unavailable:ValueError');self.assertEqual(self.reader.reads,1);self.assertEqual(self.f.calls,[]);self.assertEqual(self.start(True)['upload']['acquired'],0)
 def test_failed_attempt_does_not_reallocate_reserved_slot(self):
  self.p.register('b'*64,self.s.profile,published_refresh=True);self.reader.fail=True;r=self.start(True)
  self.assertEqual(r['upload']['held'],1);self.assertEqual(r['drive']['planned'],0);self.assertEqual(self.f.calls,[])
  # On a later pass the source remains held, not repeatedly acquired, and an
  # independently eligible Drive job can reserve the remaining ledger slot.
  r=self.start(True);self.assertEqual(r['upload']['planned'],0);self.assertEqual(r['drive']['acquired'],1);self.assertEqual(self.reader.reads,1)
 def test_stale_drive_metadata_never_downloads_or_holds_new_drive_sources(self):
  with exclusive(self.f.root/'pipeline-controller.lock'):
   r=run_locked(self.p,self.s.db,CONFIG,None,self.reader,self.s.profile,allow_acquire=True,drive_ready=False)
  self.assertEqual(r['upload']['acquired'],1);self.assertEqual(r['drive_status'],'deferred_stale_metadata');self.assertEqual(self.f.calls,[])
  self.assertEqual(self.start(True)['drive']['acquired'],1)
 def test_exclusive_controller_lock(self):
  with exclusive(self.f.root/'pipeline-controller.lock'):
   with self.assertRaises(BlockingIOError):self.start(True)
  self.assertEqual(self.reader.reads,0);self.assertEqual(self.f.calls,[])
if __name__=='__main__':unittest.main()
