import copy,unittest
from pipeline import digest
from cutover_guard import evaluate,GATES
class Guard(unittest.TestCase):
 def plan(self,mode='simulation'):
  return {'format':'ueben-cutover-plan-1','mode':mode,'profile_sha':'a'*64,'drive_config_sha':'b'*64,'frontend_origin':'https://pages.example.invalid' if mode=='simulation' else 'https://pages.singen3000.org','backend_origin':'https://backend.example.invalid' if mode=='simulation' else 'https://backend.singen3000.org','publish_origin':'https://publish.example.invalid' if mode=='simulation' else 'https://publish.singen3000.org','monthly_micros':0,'per_source_micros':0,'allow_paid':False,'allow_publish':False,'allow_scheduler_switch':True}
 def receipts(self,p,gates=None,kind='placeholder'):
  r={g:{'format':'ueben-cutover-receipt-1','gate':g,'plan_sha':digest(p),'evidence_sha':'c'*64,'kind':kind,'passed':True} for g in (GATES if gates is None else gates)};return r,{g:digest(v) for g,v in r.items()}
 def test_all_placeholders_can_test_workflow_not_production(self):
  p=self.plan();r,h=self.receipts(p);v=evaluate(p,r,h);self.assertTrue(v['simulation_ready']);self.assertFalse(v['production_ready']);self.assertEqual(v['executed_effects'],0)
 def test_dependency_order_keeps_owner_approval_until_others_ready(self):
  p=self.plan();r,h=self.receipts(p,['native_profile','authorized_source_queue']);v=evaluate(p,r,h);self.assertNotIn('owner_cutover_approval',v['ready_for_work']);self.assertIn('private_new_source_acceptance',v['ready_for_work'])
 def test_production_no_placeholders_or_foreign_receipt(self):
  p=self.plan('production_candidate');r,h=self.receipts(p)
  with self.assertRaises(ValueError):evaluate(p,r,h)
  r,h=self.receipts(p,kind='verified');p['publish_origin']='https://different.singen3000.org'
  with self.assertRaises(ValueError):evaluate(p,r,h)
 def test_positive_mock_evidence_still_no_effect_and_explicit_owner_gate(self):
  # This is isolated fixture data; not a real authorization or readiness report.
  p=self.plan('production_candidate');r,h=self.receipts(p,[g for g in GATES if g!='owner_cutover_approval'],kind='verified');v=evaluate(p,r,h);self.assertFalse(v['production_ready']);self.assertIn('owner_cutover_approval',v['ready_for_work']);self.assertEqual(v['executed_effects'],0)
 def test_no_paid_default_and_no_implicit_publish(self):
  p=self.plan();p['allow_paid']=True;r,h=self.receipts(p)
  with self.assertRaises(ValueError):evaluate(p,r,h)
  p=self.plan();p['allow_scheduler_switch']=False;p['allow_publish']=True;r,h=self.receipts(p)
  with self.assertRaises(ValueError):evaluate(p,r,h)
