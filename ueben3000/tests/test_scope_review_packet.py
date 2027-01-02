"""Actual synthetic hold→authenticated metadata packet→correction→resume."""
import unittest,copy,hashlib
from pipeline import digest
from pipeline_notation import do_transcribe,dependency,polyphony_layout
from review_exchange import evidence_packet,apply_correction,verify_evidence,b64
from scope_review_packet import inspect,evaluate
from pipeline_intake import encoded
import test_pipeline_notation as fixture

class ScopePacket(unittest.TestCase):
 def setUp(self):
  self.f=fixture.NotationPipeline('test_polyphony_scope_keeps_existing_passes_and_separate_rhythms');self.f.setUp();self.p=self.f.p
  self.issue=do_transcribe(self.p,self.f.claim,self.f.provider('journal',disagree=False,polyphonic=True))
  self.packet=evidence_packet(self.p,self.issue);self.info,self.layout,self.request=inspect(self.issue,self.packet)
  def reading(name):
   return {'format':'ueben-independent-scope-reading-1','reading_id':name,'source_sha':self.info['source_sha'],
    'layout_sha':self.info['layout_sha'],'request_sha':digest(self.request),'cells':[dict(x,role='upper-solo-lower-chorus' if x['bar']==1 else 'single-line') for x in self.info['cells']]}
  self.a=reading('independent source reading 1');self.b=reading('independent source reading 2')
 def tearDown(self):self.f.tearDown()
 def checks(self,approval=None,lock=None):
  return evaluate(self.issue,self.packet,[self.a,self.b],[digest(self.a),digest(self.b)],approval=approval,locked_approval=lock)
 def test_exact_metadata_packet_resume_without_approving_score(self):
  self.assertTrue(self.info['full_source_present']);self.assertEqual(len(self.f.calls),2)
  r=self.checks();self.assertEqual(r['state'],'held_assignment_review');self.assertIsNone(r['correction'])
  approval={'format':'ueben-independent-scope-approval-1','source_sha':self.info['source_sha'],'proposal_sha':digest(r['proposal']),'method':'independent-visual-source-review','assignments':{'B':{'lane':'Bsolo','part':'B1','label':'Bass solo'}}}
  with self.assertRaises(ValueError):self.checks(approval,'0'*64)
  corrected=self.checks(approval,digest(approval));self.assertEqual(corrected['state'],'ready_exact_scope_correction')
  apply_correction(self.p,self.issue,corrected['correction']);claim=self.p.claim(stages=['transcribe']);self.f.claim=claim
  self.assertIsNone(do_transcribe(self.p,claim,self.f.provider('journal2',disagree=False,polyphonic=True)))
  result=dependency(self.p,self.f.job,'transcribe');self.assertFalse(result['score_verified']);self.assertEqual(self.p.stage(self.f.job,'verify')['state'],'pending')
  self.assertEqual(polyphony_layout(self.p,self.f.job)['manifest']['lanes'][-1]['lane'],'Bsolo');self.assertEqual(len(self.f.calls),6)
 def test_disagreement_keeps_exact_crop_and_does_not_send_correction(self):
  self.b['cells'][1]['role']='unknown'
  r=self.checks();self.assertEqual(r['state'],'held_exact_disagreement');self.assertIsNone(r['correction'])
  self.assertEqual(r['proposal']['issues'][0]['crop_sha'],self.info['cells'][1]['crop_sha']);self.assertEqual(self.p.stage(self.f.job,'transcribe')['state'],'held');self.assertEqual(len(self.f.calls),2)
 def test_bounded_packet_missing_nonanchor_source_never_fills_it(self):
  ev,objects=verify_evidence(self.issue,self.packet)
  # Synthetic transport fixture equivalent to an oversized original PDF:
  # retain exact anchor/layout/request, omit the other source regions.
  dropped={self.info['source_sha'],*self.request['all_system_crop_shas'][1:]}
  ev={**ev,'artifacts':[h for h in ev['artifacts'] if h not in dropped]}
  raw=encoded(ev);h=hashlib.sha256(raw).hexdigest();rid=digest({'job':ev['job'],'stage':ev['stage'],'input':ev['input_sha'],'evidence':h})
  packet={'format':'ueben-review-evidence-packet-1','review_id':rid,'evidence_sha':h,'input_sha':ev['input_sha'],'artifacts':{h:b64(raw),**{x:b64(objects[x]) for x in ev['artifacts']}}}
  r=evaluate(rid,packet,[],[]);self.assertEqual(r['state'],'held_missing_source_regions');self.assertIsNone(r['correction']);self.assertIn(self.request['all_system_crop_shas'][1],r['scope']['missing_crop_shas'])
 def test_packet_bytes_or_reading_locks_cannot_be_substituted(self):
  altered=copy.deepcopy(self.packet);altered['artifacts'][self.info['request_sha']]='e30='
  with self.assertRaises(ValueError):inspect(self.issue,altered)
  with self.assertRaises(ValueError):evaluate(self.issue,self.packet,[self.a,self.b],['0'*64,digest(self.b)])
if __name__=='__main__':unittest.main()
