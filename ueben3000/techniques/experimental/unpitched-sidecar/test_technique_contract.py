import unittest
from copy import deepcopy
from synthetic_fixture import fixture,relock
from technique_contract import *

class ContractTests(unittest.TestCase):
 def fresh(self):
  b=fixture();return b,relock(b)
 def compile(self,b,lock=None,*,sync_receipts=False):return compile_sidecar(*b,lock or relock(b,sync_receipts=sync_receipts))
 def bad(self,b,match=None,sync=False,lock=None):
  with self.assertRaisesRegex(ContractError,match or '.'):
   self.compile(b,lock,sync_receipts=sync)
 def test_valid_partition_and_cross_bar_phrase(self):
  b,k=self.fresh();s=self.compile(b,k)
  self.assertEqual(len(s['full_event_ledger']),12);self.assertEqual(len(s['normal_note_event_ids']),3);self.assertEqual(len(s['true_rests']),4);self.assertEqual(sum(len(x['events']) for x in s['phrases']),5)
  self.assertEqual(s['phrases'][0]['event_ids'],['L-S-1-2','L-S-1-3','L-S-2-0','L-S-2-1']);self.assertEqual(s['phrases'][0]['start_frame'],50);self.assertEqual(s['phrases'][0]['end_frame'],150)
  self.assertEqual(s['holds'],['shout-placeholder-test']); self.assertFalse(s['publication_allowed']);self.assertEqual(s['normal_profile_sha'],k.normal_profile_sha)
 def test_exact_source_lock(self):
  b,k=self.fresh();bad=(b'forged',*b[1:]);self.bad(bad,'source bytes',lock=k)
 def test_exact_canonical_lock(self):
  b,k=self.fresh();b[1]['events'][0]['pitch']='D4';self.bad(b,'Canonical lock',lock=k)
 def test_exact_review_lock(self):
  b,k=self.fresh();b[2][0]['reviewer']='other';self.bad(b,'review lock',lock=k)
 def test_review_disagreement_even_relocked(self):
  b,k=self.fresh();b[2][1]['events'][2]['technique']='speech_shout';self.bad(b,'review disagreement')
 def test_duplicate_review_identity(self):
  b,k=self.fresh();b[2][1]['reviewer']=b[2][0]['reviewer'];self.bad(b,'distinct independently persisted')
 def test_missing_source_event(self):
  b,k=self.fresh();b[1]['events'].pop(1);self.bad(b,'coverage/geometry',sync=True)
 def test_duplicate_source_event(self):
  b,k=self.fresh();b[1]['events'].insert(1,deepcopy(b[1]['events'][0]));self.bad(b,'Duplicate or foreign',sync=True)
 def test_no_null_pitch_inference(self):
  b,k=self.fresh();b[1]['events'][0]['pitch']=None;self.bad(b,'Pitched note',sync=True)
 def test_no_true_rest_reclassification(self):
  b,k=self.fresh();b[1]['events'][1]['technique']='speech_whisper';self.bad(b,'True rest',sync=True)
 def test_no_dynamic_implied_technique(self):
  b,k=self.fresh();e=b[1]['events'][2];e['marking']['dynamics']='pp';self.bad(b,'marking: unexpected',sync=True)
 def test_no_missing_marking(self):
  b,k=self.fresh();b[1]['events'][2]['marking']=None;self.bad(b,'marking: unexpected',sync=True)
 def test_wrong_part_rejected(self):
  b,k=self.fresh();b[1]['events'][2]['part']='B';self.bad(b,'foreign source event scope',sync=True)
 def test_existing_ties_preserved_not_reinterpreted(self):
  b,k=self.fresh();b[1]['events'][0]['tie_start']=True;self.bad(b,'Broken or unsupported source tie',sync=True)
 def test_timing_lock(self):
  b,k=self.fresh();b[3]['events'][0]['end_frame']=22;self.bad(b,'Timing lock',lock=k)
 def test_grid_anchor_cannot_move(self):
  b,k=self.fresh();b[3]['events'][2]['anchor_frame']=56;self.bad(b,'attack moved')
 def test_grid_beat_end_cannot_move(self):
  b,k=self.fresh();b[3]['events'][0]['end_frame']=26;self.bad(b,'time differs')
 def test_timing_wrong_source_bar(self):
  b,k=self.fresh();b[3]['events'][2]['bar']=2;self.bad(b,'scope/beat geometry differs')
 def test_timing_omission(self):
  b,k=self.fresh();b[3]['events'].pop();self.bad(b,'Timed ledger omitted')
 def test_no_partial_profile_override(self):
  b,k=self.fresh();b[4]['profiles'][0]['model_sha']='a'*64;self.bad(b,'Whisper profile pin')
 def test_no_modified_inventory(self):
  b,k=self.fresh();x=b[4]['profiles'][0];x['inventory'].append('ǃ');x['inventory_sha']=digest(x['inventory']);self.bad(b,'Whisper profile pin')
 def test_shout_may_not_enable_render(self):
  b,k=self.fresh();b[4]['profiles'][1]['experimental_render']=True;self.bad(b,'Placeholder shout')
 def test_no_publication(self):
  b,k=self.fresh();b[4]['profiles'][0]['publication']=True;self.bad(b,'cannot publish')
 def test_realization_lock(self):
  b,k=self.fresh();b[5]['event_phones'][0]['phones'][0]['phone']='b';self.bad(b,'Unreviewed realization',lock=k)
 def test_phone_unknown(self):
  b,k=self.fresh();b[5]['event_phones'][0]['phones'][0]['phone']='ǃ';self.bad(b,'Unsupported exact phone')
 def test_no_tag_injection(self):
  b,k=self.fresh();b[5]['event_phones'][0]['phones'][0]['phone']='<hushed_whisper>';self.bad(b,'Unsupported exact phone')
 def test_phone_overlap(self):
  b,k=self.fresh();b[5]['event_phones'][0]['phones'][1]['start_frame']=59;self.bad(b,'noncontiguous')
 def test_phone_too_short(self):
  b,k=self.fresh();x=b[5]['event_phones'][0]['phones'];x[0]['end_frame']=56;x[1]['start_frame']=56;self.bad(b,'Unsupported short')
 def test_attack_mismatch(self):
  b,k=self.fresh();b[5]['event_phones'][0]['phones'][0]['start_frame']=54;self.bad(b,'anchor mismatch')
 def test_sustained_cannot_stop_early(self):
  b,k=self.fresh();x=b[5]['event_phones'][2];x['phones'][0]['end_frame']=120;x['release_end_frame']=120;self.bad(b,'Sustained source')
 def test_sustained_nucleus_cannot_be_replaced_with_long_consonant(self):
  b,k=self.fresh();x=b[5]['event_phones'][2];x['phones'][0]['end_frame']=105;x['phones'].append({'phone':'s','start_frame':105,'end_frame':125,'role':'consonant'});self.bad(b,'shorten its reviewed nucleus')
 def test_sustain_source_grid_cannot_move(self):
  b,k=self.fresh();b[3]['events'][4]['sustain_until_frame']=120;self.bad(b,'nucleus endpoint moved')
 def test_release_endpoint_exact(self):
  b,k=self.fresh();b[5]['event_phones'][0]['release_end_frame']=67;self.bad(b,'release endpoint')
 def test_lost_event_plan(self):
  b,k=self.fresh();b[5]['event_phones'].pop();self.bad(b,'lost source events')
 def test_phrase_omission(self):
  b,k=self.fresh();b[5]['phrases'].pop();self.bad(b,'did not account')
 def test_phrase_cannot_merge_over_source_event(self):
  b,k=self.fresh();x=b[5]['phrases'][0];x['event_ids'].pop(1);self.bad(b,'crosses explicit rest or pitched event')
 def test_phrase_no_rest_borrow(self):
  b,k=self.fresh();b[5]['phrases'][0]['start_frame']=49;self.bad(b,'crosses exact source interval')
 def test_context_must_fit(self):
  b,k=self.fresh();b[4]['profiles'][0]['min_lead_frames']=6;self.bad(b,'Native context cannot fit')
 def test_no_mixed_parts(self):
  b,k=self.fresh();b[5]['phrases'][0]['part']='B';self.bad(b,'crosses exact source interval or lane')
 def test_placeholder_render_rejected_and_candidate_isolated(self):
  b,k=self.fresh();s=self.compile(b,k);h=digest(s);x=require_isolated_render(s,'original-whisper-test',b[4],k,h);self.assertTrue(x['experimental_only']);self.assertFalse(x['publication_allowed'])
  with self.assertRaisesRegex(ContractError,'Placeholder shout'):require_isolated_render(s,'shout-placeholder-test',b[4],k,h)
  s['phrases'][0]['start_frame']=1
  with self.assertRaisesRegex(ContractError,'wrong sidecar/profile'):require_isolated_render(s,'original-whisper-test',b[4],k,h)
 def test_production_source_held(self):
  b,k=self.fresh();b[1]['synthetic_fixture']=False;self.bad(b,'Only authorized synthetic fixtures',sync=True)

if __name__=='__main__':unittest.main()
