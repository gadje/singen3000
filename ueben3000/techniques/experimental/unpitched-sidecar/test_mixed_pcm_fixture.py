import unittest
import numpy as np
from synthetic_fixture import fixture,relock
from technique_contract import compile_sidecar,digest,ContractError,HOP
from mixed_pcm_fixture import assemble_fixture

class Mix(unittest.TestCase):
 def setUp(self):
  b=fixture();self.locks=relock(b);self.sidecar=compile_sidecar(*b,self.locks);self.timing=b[3];self.profiles=b[4];self.h=digest(self.sidecar)
  total=self.sidecar['frames_total']*HOP;self.n={p:np.zeros(total,np.int16) for p in ('S','B')};ids=set(self.sidecar['normal_note_event_ids']);
  for e in self.timing['events']:
   if e['event_id'] in ids:self.n[e['part']][e['start_frame']*HOP:e['end_frame']*HOP]=100 # test signal only
  self.whisper=next(x for x in self.sidecar['phrases'] if x['phrase_id']=='original-whisper-test');ns=(self.whisper['end_frame']-self.whisper['start_frame'])*HOP
  self.w={'original-whisper-test':np.random.default_rng(42).integers(-100,101,ns,dtype=np.int16)} # original synthetic alignment stimulus, not actual whisper
 def assemble(self):return assemble_fixture(self.sidecar,self.h,self.timing,self.profiles,self.locks,self.n,self.w)
 def test_partial_fixture_preserves_exact_silence_and_blocks_release(self):
  report,pcm=self.assemble();self.assertFalse(report['publication_allowed']);self.assertFalse(report['performance_approved']);self.assertEqual(report['held_phrase_ids'],['shout-placeholder-test'])
  for r in self.sidecar['true_rests']:self.assertFalse(np.any(pcm[r['part']][r['start_frame']*HOP:r['end_frame']*HOP]))
  self.assertFalse(np.any(pcm['B'][100*HOP:125*HOP]));self.assertEqual(report['samples_per_part'],200*HOP)
 def test_reject_ordinary_leakage(self):
  self.n['S'][50*HOP]=1
  with self.assertRaises(ContractError):self.assemble()
 def test_reject_placeholder_audio(self):
  self.w['shout-placeholder-test']=np.zeros(25*HOP,np.int16)
  with self.assertRaises(ContractError):self.assemble()
 def test_reject_bad_length_gain_and_missing_input(self):
  original=self.w['original-whisper-test'];self.w['original-whisper-test']=original[:-1]
  with self.assertRaises(ContractError):self.assemble()
  self.w['original-whisper-test']=np.full(len(original),32767,np.int16)
  with self.assertRaises(ContractError):self.assemble()
  self.w.clear()
  with self.assertRaises(ContractError):self.assemble()
 def test_reject_changed_lock(self):
  self.sidecar['frames_total']+=1
  with self.assertRaises(ContractError):self.assemble()
