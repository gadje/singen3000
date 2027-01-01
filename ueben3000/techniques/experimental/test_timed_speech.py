import unittest
import numpy as np
from timed_speech import Event, place_from_exact_timing, validate_native_audio, SR, HOP

class TestRoute(unittest.TestCase):
    def event(self,**change):
        d=dict(source_event_id='original-test-1',technique='speech_whisper',start_frame=10,end_frame=20,lang='en',text='pencil',source_sha256='0'*64);d.update(change)
        return Event(**d)
    def test_strict_event(self):
        for change in ({'pitch':60},{'technique':'sing'},{'lang':'xx'},{'source_sha256':'invalid'},{'end_frame':10}):
            with self.assertRaises(ValueError):self.event(**change)
    def test_placement(self):
        stem=np.zeros(30*HOP,np.float32);sound=np.ones(10*HOP,np.float32)*.001
        result=place_from_exact_timing(stem,self.event(),sound,SR)
        self.assertEqual(result['start_sample'],10*HOP);self.assertEqual(result['end_sample'],20*HOP)
        self.assertFalse(np.any(stem[:10*HOP]));self.assertFalse(np.any(stem[20*HOP:]));
        with self.assertRaisesRegex(ValueError,'overwrite'):place_from_exact_timing(stem,self.event(),sound,SR)
    def test_wrong_duration_not_clipped_or_padded(self):
        event=self.event();stem=np.zeros(30*HOP,np.float32)
        for n in [10*HOP+1, 8*HOP]:
            with self.assertRaises(ValueError):place_from_exact_timing(stem,event,np.ones(n,np.float32),SR)
        self.assertFalse(np.any(stem))
    def test_synthetic_acoustic_gate(self):
        # Original deterministic technical stimuli, not a model audition or
        # musical reproduction. They test only the preliminary gate logic.
        hiss=np.random.default_rng(42).normal(0,.01,SR).astype(np.float32)
        tone=np.sin(2*np.pi*220*np.arange(SR)/SR)*.1
        self.assertLessEqual(validate_native_audio(hiss,SR,'speech_whisper',0.)['wave_periodic_fraction'],.10)
        self.assertGreaterEqual(validate_native_audio(tone,SR,'speech_shout',1.)['wave_periodic_fraction'],.15)
        for invalid in ('sing','pitched_shout','unknown'):
            with self.assertRaises(ValueError):validate_native_audio(tone,SR,invalid,1.)
        with self.assertRaises(ValueError):validate_native_audio(tone,SR,'speech_shout',float('nan'))
        with self.assertRaises(ValueError):place_from_exact_timing(np.zeros(30*HOP,np.float32),self.event(),np.full(10*HOP,np.nan),SR)
    def test_reject_voiced_whisper_and_silence(self):
        x=np.sin(2*np.pi*220*np.arange(SR)/SR)*.1
        with self.assertRaisesRegex(ValueError,'voiced'):validate_native_audio(x,SR,'speech_whisper',0.)
        with self.assertRaises(ValueError):validate_native_audio(np.zeros(SR),SR,'speech_shout',0.)

if __name__=='__main__':unittest.main()
