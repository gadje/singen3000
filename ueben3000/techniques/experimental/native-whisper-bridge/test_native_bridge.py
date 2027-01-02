import json,unittest,copy
from pathlib import Path
import numpy as np
from scipy.io.wavfile import read
from native_bridge import *
class BridgeTests(unittest.TestCase):
 @classmethod
 def setUpClass(cls):cls.sidecar,cls.locks,cls.sha,cls.profile,cls.timing=load_locked();cls.report=json.loads((ROOT/'native-bridge-report.json').read_text())
 def test_locked_source_to_sidecar(self):
  self.assertEqual(contract.digest(self.sidecar),self.sha);self.assertEqual(len(self.sidecar['full_event_ledger']),12);self.assertEqual(self.sidecar['holds'],['shout-held']);self.assertFalse(self.sidecar['publication_allowed']);self.assertEqual(self.sidecar['frames_total'],172)
 def test_exact_native_identity_and_frame_map(self):
  for p in self.report['whisper_phrases']:
   self.assertEqual(p['native_identity_max_delta'],0);self.assertEqual(p['applied_durations'],p['actual_frame_token_counts']);self.assertEqual(p['native_f0_voiced_fraction'],0);self.assertLessEqual(p['waveform_periodic_fraction'],.10);self.assertLess(p['leading_rms_dbfs'],-55);self.assertLess(p['tail_rms_dbfs'],-55)
   for e in p['reviewed_phone_bounds']:
    self.assertGreater(e['actual_interval_rms_dbfs'],-55)
    for ph in e['phones']:
     self.assertLessEqual(abs(ph['start_rounding_error_ms']),1000*256/24000/2+1e-8);self.assertLessEqual(abs(ph['end_rounding_error_ms']),1000*256/24000/2+1e-8)
     if ph['role']=='consonant':self.assertEqual(ph['natural_duration_frames'],ph['applied_duration_frames'])
 def test_decoded_shared_rest_and_exact_mix(self):
  _,s=read(ROOT/'technical-whisper-S.wav');_,b=read(ROOT/'technical-placeholder-tone-B.wav');sr,m=read(ROOT/'Ueben3000-Original-Synthetic-Typed-Timing-Proof.wav');self.assertEqual(sr,44100);self.assertEqual(len(m),172*512);self.assertTrue(np.array_equal(m.astype(np.int32),s.astype(np.int32)+b.astype(np.int32)));self.assertFalse(np.any(s[84*512:105*512]));self.assertFalse(np.any(b[84*512:105*512]));self.assertFalse(np.any(m[84*512:105*512]));self.assertLess(np.max(abs(m.astype(np.int32))),32767)
 def test_shout_no_artifact_and_guard(self):
  self.assertFalse((ROOT/'technical-shout-A.wav').exists());self.assertEqual(self.report['held_source_events'][0]['audio_artifact'],None)
  with self.assertRaises(contract.ContractError):contract.require_isolated_render(self.sidecar,'shout-held',self.profile,self.locks,self.sha)
 def test_immutable_sidecar_and_profiles(self):
  bad=copy.deepcopy(self.sidecar);bad['phrases'][0]['events'][0]['phones'][0]['phone']='b'
  with self.assertRaises(contract.ContractError):contract.require_isolated_render(bad,'whisper-one',self.profile,self.locks,self.sha)
 def test_consonant_duration_infeasible_rejected(self):
  p=copy.deepcopy(self.sidecar['phrases'][0]);tokens,slices,_=native_feed(p);timed={x['event_id']:x for x in self.timing['events']};natural=self.report['whisper_phrases'][0]['natural_durations'];p['events'][0]['phones'][0]['end_frame']+=2;p['events'][0]['phones'][1]['start_frame']+=2
  with self.assertRaisesRegex(ValueError,'Consonant duration'):allocation(p,tokens,slices,natural,timed)
 def test_sustained_nucleus_infeasible_rejected(self):
  p=copy.deepcopy(self.sidecar['phrases'][0]);tokens,slices,_=native_feed(p);timed={x['event_id']:x for x in self.timing['events']};natural=self.report['whisper_phrases'][0]['natural_durations'];p['events'][0]['phones'][1]['end_frame']+=8
  with self.assertRaisesRegex(ValueError,'Sustained/vowel duration'):allocation(p,tokens,slices,natural,timed)
 def test_no_unknown_phone_fallback(self):
  p=copy.deepcopy(self.sidecar['phrases'][0]);p['events'][0]['phones'][0]['phone']='ǃ'
  with self.assertRaisesRegex(ValueError,'Unsupported direct model symbol'):native_feed(p)
 def test_technical_pitch_must_remain_explicit_placeholder(self):
  s=copy.deepcopy(self.sidecar);next(e for e in s['full_event_ledger'] if e['event_id']=='B-0')['pitch']='F3'
  with self.assertRaisesRegex(ValueError,'Technical fixture only'):tone_placeholder(s,self.timing)
 def test_quiet_phoneme_evidence_not_hidden(self):
  self.assertEqual({(f['event_id'],f['phone']) for f in self.report['acoustic_phone_review_flags']},{('S-4','m'),('S-5','n')});self.assertFalse(self.report['publication_allowed'])
if __name__=='__main__':unittest.main()
