import tempfile,unittest
from unittest.mock import patch
from pathlib import Path
from pipeline import Pipeline
from stage_executor import tick,STAGES
class StageExecutor(unittest.TestCase):
 def test_bounded_and_no_publish_or_api(self):
  with tempfile.TemporaryDirectory() as d:
   p=Pipeline(Path(d)/'p');calls=[]
   class R:
    def run_one(self,stages):
     self.assertions=stages;calls.append(stages);return {'state':'done'}
   r=R()
   try:
    with patch('stage_executor.sync_worker',return_value={'offered':1,'consumed':0}) as s:
     result=tick(p,r,None,b'public',b'private',limit=3)
    self.assertEqual(len(calls),3);self.assertEqual(result['done'],3);self.assertEqual(result['reviews_offered'],2);self.assertEqual(s.call_count,2);self.assertNotIn('publish',r.assertions);self.assertNotIn('live_verify',r.assertions);self.assertEqual(r.assertions,STAGES)
   finally:p.close()
 def test_isolated_review_transport_failure_does_not_skip_local_work(self):
  with tempfile.TemporaryDirectory() as d:
   p=Pipeline(Path(d)/'p')
   class R:
    def run_one(self,stages):return None
   try:
    with patch('stage_executor.sync_worker',side_effect=RuntimeError('test transport unavailable')):
     result=tick(p,R(),None,b'public',b'private',limit=1)
    self.assertEqual(result,{'review_transport_pending':2})
   finally:p.close()
if __name__=='__main__':unittest.main()
