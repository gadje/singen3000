"""Resumable controller trials with explicit synthetic transport doubles."""
import unittest,json
from unittest.mock import patch
from pipeline import digest
from member_visibility_client import advance,VisibilityClient
from test_member_visibility import VisibilityProof
class FixtureClient:
 def __init__(self,origin,previous=None):
  self.origin=origin;self.current=previous;self.approvals=0;self.rollbacks=0;self.suspensions=0;self.lose_approval=False;self.lose_rollback=False
 def status(self,source):return self.current
 def reconcile(self,proof):
  if self.current and self.current['proof_sha']==digest(proof):return self.current
  assert (self.current['proof_sha'] if self.current else None)==proof['previous_proof'];return None
 def approve(self,proof):
  self.approvals+=1;self.current={'source':proof['source'],'package':proof['package'],'rights_sha':proof['rights_sha'],'proof_sha':digest(proof),'generation':self.current['generation']+1 if self.current else 0,'enabled':True}
  if self.lose_approval:raise RuntimeError('lost approval response')
  return self.current
 def restore(self,active,previous,fail):
  if self.current['proof_sha']==previous['proof_sha']:return self.current
  assert self.current==active;self.rollbacks+=1;self.current={**previous,'generation':active['generation']+1}
  if self.lose_rollback:raise RuntimeError('lost rollback response')
  return self.current
 def suspend(self,active,fail):self.suspensions+=1;self.current={**active,'enabled':False,'generation':active['generation']+1};return self.current
class FixtureReader:
 def __init__(self,back,fail=False):self.back=back;self.fail=fail;self.reads=0
 def verify(self,p,job,active):
  self.reads+=1
  if self.fail:raise ValueError('synthetic bad readback')
  return {'format':'ueben-member-visibility-readback-1','origin':self.back,'source':active['source'],'package':active['package'],'proof_sha':active['proof_sha'],'audio':json.loads(p.artifact(active['package']).read_text())['audio'],'private_access':True}
class DurableVisibility(unittest.TestCase):
 def setUp(self):
  self.fx=VisibilityProof('test_exact_receipt_chain_and_expected_member_cas');self.fx.setUp();self.fx.origin='http://127.0.0.1:8899';self.fx.staging='http://127.0.0.1:8898';self.fx.fill()
  self.p=self.fx.p;self.job=self.fx.job;self.previous={'source':self.fx.source,'package':'d'*64,'rights_sha':'e'*64,'proof_sha':'f'*64,'generation':4,'enabled':True}
 def tearDown(self):self.fx.tearDown()
 def test_lost_approval_adopts_exact_durable_proof(self):
  c=FixtureClient(self.fx.origin,self.previous);reader=FixtureReader(c.origin);c.lose_approval=True
  with self.assertRaises(RuntimeError):advance(self.p,self.job,c,reader)
  c.lose_approval=False;r=advance(self.p,self.job,c,reader);self.assertEqual(r['state'],'verified');self.assertEqual(c.approvals,1);self.assertEqual(reader.reads,1);self.assertEqual(advance(self.p,self.job,c,reader),r);self.assertEqual(reader.reads,1)
 def test_failed_member_readback_rolls_back_once_even_after_lost_response(self):
  c=FixtureClient(self.fx.origin,self.previous);reader=FixtureReader(c.origin,True);c.lose_rollback=True
  with self.assertRaises(RuntimeError):advance(self.p,self.job,c,reader)
  c.lose_rollback=False;r=advance(self.p,self.job,c,reader);self.assertEqual(r['state'],'rolled_back');self.assertEqual(c.approvals,1);self.assertEqual(c.rollbacks,1);self.assertEqual(c.current['proof_sha'],self.previous['proof_sha']);self.assertEqual(reader.reads,1);self.assertEqual(advance(self.p,self.job,c,reader),r)
 def test_failed_first_member_candidate_is_suspended(self):
  c=FixtureClient(self.fx.origin);r=advance(self.p,self.job,c,FixtureReader(c.origin,True));self.assertEqual(r['state'],'suspended');self.assertEqual(c.suspensions,1);self.assertFalse(c.current['enabled'])
 def test_refuse_nonlocal_or_real_activation(self):
  with self.assertRaises(ValueError):VisibilityClient('https://example.invalid','a'*64,local_test=True)
  with self.assertRaises(ValueError):VisibilityClient('http://127.0.0.1:1234','a'*64)
if __name__=='__main__':unittest.main()
