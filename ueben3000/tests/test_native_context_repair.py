"""Source-only technical fixtures exercising new adapter, no model synthesis."""
import unittest
import numpy as np
from native_context_repair import repair_part
from native_repair import scan
from native_render import HOP
from rest_cleanup import rest_envelope
from test_native_repair import Model,syllable,tone

class Context(unittest.TestCase):
    def test_existing_approved_profile_is_bit_identical(self):
        # Context-only adapter must not change any original locked profile file.
        from pipeline_compile import native_profile
        from pipeline import digest
        self.assertEqual(digest(native_profile()),'9c8eee8f41dcc679e6c9ef6a63b1431b4d3636ed6d9c4f3bcb06e4520e63bcbe')
    def test_context_variant_can_repair_lone_vowel_without_changing_phones(self):
        p={'part':'B2','syllables':[syllable(['aa'],[(50,120,60)]),syllable(['aa'],[(160,230,62)])]}
        y=np.zeros(280*HOP,np.float32);y[160*HOP:230*HOP]=tone(160,230,62)
        pr={'sustained_flags':scan(y,p),'gain':1.0};m=Model()
        result,bad,report=repair_part(y,p,'Alex Floarea Awaken',m,pr,rest_envelope)
        self.assertEqual(bad,[]);self.assertEqual(report[0]['kind'],'native-context-window')
        self.assertEqual(report[0]['context']['patch_frames'],[50,120])
        self.assertTrue(all(caps is None and phones['syllable0']==['aa'] for phones,caps in m.calls))
        self.assertTrue(np.allclose(result[:50*HOP],y[:50*HOP],atol=1/32767))
        self.assertTrue(np.allclose(result[120*HOP:],y[120*HOP:],atol=1/32767))
    def test_context_variant_failed_keeps_original_and_is_bounded(self):
        p={'part':'B2','syllables':[syllable(['aa'],[(50,120,60)]),syllable(['aa'],[(120,190,62)])]}
        y=np.zeros(240*HOP,np.float32);pr={'sustained_flags':scan(y,p),'gain':1.0};m=Model(True)
        result,bad,report=repair_part(y,p,'Alex Floarea Awaken',m,pr,rest_envelope,max_transition_attempts=1)
        self.assertEqual(report,[]);self.assertEqual(bad,pr['sustained_flags']);self.assertEqual(len(m.calls),1);self.assertTrue(np.array_equal(result,y))
