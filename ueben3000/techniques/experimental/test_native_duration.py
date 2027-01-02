import json,unittest
from pathlib import Path
import numpy as np
from scipy.io.wavfile import read
from timed_native_audition import allocate_bounded
from timed_phrase_segments import PHRASES,RESTS,TOTAL,REHEARSAL_HOP,allocate,prepared
class TestTiming(unittest.TestCase):
 def test_no_consonant_changes(self):
  self.assertEqual(allocate_bounded([4,8],['p','ɑ'],15).tolist(),[4,11])
 def test_reject_infeasible(self):
  for n in (1,5,50):
   with self.assertRaises(ValueError):allocate_bounded([4,8],['p','ɑ'],n)
  with self.assertRaises(ValueError):allocate_bounded([4,8],['p','t'],12)
 def test_invalid_native_frames(self):
  for arr in ([0,8],[4.5,8],[float('nan'),8],[4],[True,False],[4,99999]):
   with self.subTest(arr=arr),self.assertRaises(ValueError):allocate_bounded(arr,['p','ɑ'],15)
  with self.assertRaises(ValueError):allocate_bounded([4,8],['p','ɑ'],15.5)
 def test_exported_zero_rest(self):
  sr,a=read('timed-phrase-segments.wav');self.assertEqual(sr,44100);self.assertEqual(len(a),TOTAL*REHEARSAL_HOP)
  for x,y in RESTS:self.assertFalse(np.any(a[x*REHEARSAL_HOP:y*REHEARSAL_HOP]))
 def test_actual_frame_map_and_source(self):
  d=json.loads(Path('timed-phrase-segments-report.json').read_text());self.assertEqual(d['identity_max_delta'],0);self.assertEqual(d['total_samples'],d['expected_samples'])
  for phrase in d['phrases']:
   self.assertEqual(phrase['applied_durations'],phrase['regulator_frame_token_counts']); self.assertEqual(phrase['native_unvoiced_fraction'],1);self.assertLessEqual(phrase['periodic_wave_fraction'],.1);self.assertLess(phrase['start_rms_db'],-55);self.assertLess(phrase['tail_rms_db'],-55)
   for b in phrase['bounds']:
    self.assertLessEqual(abs(b['rounding_error_ms']),1000*256/24000/2+1e-8)
    self.assertEqual(b['native_frames_per_phone'][0],b['applied_frames_per_phone'][0])
 def test_bad_lead_rejected(self):
  p=PHRASES[0]; tokens,groups,_=prepared(p);n=[1]*len(tokens)
  with self.assertRaisesRegex(ValueError,'opening context'):allocate(p,tokens,groups,n)
if __name__=='__main__':unittest.main()
