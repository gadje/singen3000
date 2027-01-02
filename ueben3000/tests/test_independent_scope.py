"""Original synthetic source layout, metadata-only review and explicit mapping."""
import unittest,copy
from pipeline import digest
from independent_scope import compare_readings,reviewed_initial_plan
import test_pipeline_notation as fixture
from pipeline_notation import dependency

class Scope(unittest.TestCase):
 def setUp(self):
  self.f=fixture.NotationPipeline('test_localizes_only_disagreement_and_keeps_draft_unverified');self.f.setUp();self.layout=dependency(self.f.p,self.f.job,'layout');c=self.layout['chunks'];self.request={'format':'ueben-independent-voice-scope-request-1','source_sha':self.layout['source_sha'],'layout_sha':digest(self.layout),'anchor_crop_sha':c[0]['crop_sha'],'affected_cells':[{'bar':1,'lane':'B','kinds':['independent-voice']}],'all_system_crop_shas':[x['crop_sha'] for x in c],'previous_scope_sha':None}
  self.a={'format':'ueben-independent-scope-reading-1','reading_id':'first-source-visual','source_sha':self.layout['source_sha'],'layout_sha':digest(self.layout),'request_sha':digest(self.request),'cells':[{'bar':1,'parent':'B','crop_sha':c[0]['crop_sha'],'role':'upper-solo-lower-chorus'},{'bar':2,'parent':'B','crop_sha':c[1]['crop_sha'],'role':'single-line'}]};self.b=copy.deepcopy(self.a);self.b['reading_id']='second-source-visual'
 def tearDown(self):self.f.tearDown()
 def compared(self):return compare_readings(self.layout,self.request,self.a,self.b,[digest(self.a),digest(self.b)])
 def test_agreed_proposal_requires_exact_further_source_review(self):
  proposal=self.compared();self.assertEqual(proposal['issues'],[]);self.assertEqual(proposal['lanes'],[{'parent':'B','role':'upper-solo-lower-chorus','bars':[1]}]);r={'format':'ueben-independent-scope-approval-1','source_sha':self.layout['source_sha'],'proposal_sha':digest(proposal),'method':'independent-visual-source-review','assignments':{'B':{'lane':'Bsolo','part':'B1','label':'B solo'}}};plan=reviewed_initial_plan(self.layout,self.request,proposal,r,digest(proposal),digest(r));self.assertEqual(plan['lanes'][0]['lane'],'Bsolo')
  with self.assertRaises(ValueError):reviewed_initial_plan(self.layout,self.request,proposal,r,digest(proposal),'0'*64)
 def test_disagree_on_exit_keeps_exact_cell(self):
  self.b['cells'][1]['role']='upper-solo-lower-chorus';p=self.compared();self.assertEqual(p['lanes'],[]);self.assertEqual(p['issues'][0]['bar'],2);self.assertEqual(p['issues'][0]['crop_sha'],self.layout['chunks'][1]['crop_sha'])
 def test_agree_on_new_active_bar_without_second_hold(self):
  for x in (self.a,self.b):x['cells'][1]['role']='upper-solo-lower-chorus'
  self.assertEqual(self.compared()['lanes'][0]['bars'],[1,2])
 def test_missing_crops_or_duplicate_cells_rejected(self):
  self.b['cells'].pop()
  with self.assertRaises(ValueError):self.compared()
  self.b['cells'].append(copy.deepcopy(self.b['cells'][0]))
  with self.assertRaises(ValueError):self.compared()
 def test_no_guess_when_original_flag_disagrees(self):
  for x in (self.a,self.b):x['cells'][0]['role']='single-line'
  self.assertEqual(self.compared()['issues'][0]['kind'],'trigger-not-confirmed')
 def test_external_hash_and_independent_identity_required(self):
  with self.assertRaises(ValueError):compare_readings(self.layout,self.request,self.a,self.b,['0'*64,digest(self.b)])
  self.b=copy.deepcopy(self.a)
  with self.assertRaises(ValueError):self.compared()
