import os
import unittest
from pathlib import Path
import sys
sys.path[:0]=[str(Path(__file__).resolve().parents[1]),str(Path(__file__).resolve().parents[1]/"runtime")]
from types import SimpleNamespace
import numpy as np
from native_render import SR,HOP,FPS
from rest_cleanup import rest_envelope
from native_repair import repair_part,scan,ids,hum_candidate,splice,clipped_notes

def syllable(phones,notes):
    return {'language':'en','phonemes':phones,'nucleus':0,
            'notes':[{'start_frame':a,'end_frame':b,'midi':p,'gain':1.0} for a,b,p in notes]}

def tone(a,b,midi):
    return (.06*np.sin(2*np.pi*440*2**((midi-69)/12)*np.arange((b-a)*HOP)/SR)).astype(np.float32)

class Model:
    def __init__(self,fail=False):
        self.variance=SimpleNamespace(names=[]);self.calls=[];self.fail=fail
    def synth(self,syllables,ph,steps=20,consonant_caps=None):
        self.calls.append((ph,consonant_caps))
        first=round(syllables[0]['start']*FPS)-43;last=round(syllables[-1]['end']*FPS)+43
        y=np.zeros((last-first)*HOP,np.float32)
        for s in syllables:
            for n in s['notes']:
                a=round(n['start']*FPS);b=round(n['end']*FPS);l=(a-first)*HOP;r=(b-first)*HOP
                if not self.fail:y[l:r]=tone(a,b,n['pitch'])
        return y,first*HOP,{'start_frame':first,'frames':last-first,'duration_predictor_calls':1,'pitch_predictor_calls':1,'variance_predictor_calls':0,'variance_parameters':[]}

class RepairTests(unittest.TestCase):
    def setUp(self):
        self.part={'part':'A2','syllables':[syllable(['aa'],[(50,120,60)]),syllable(['m'],[(150,300,64),(300,420,65),(420,650,67)]),syllable(['aa'],[(690,760,69)])]}
        self.y=np.zeros(800*HOP,np.float32)
        self.y[50*HOP:120*HOP]=tone(50,120,60);self.y[690*HOP:760*HOP]=tone(690,760,69)
        self.pr={'sustained_flags':scan(self.y,self.part),'gain':1.0}
    def test_select_same_bank_hum_only_and_retain_outside(self):
        m=Model();y,bad,report=repair_part(self.y,self.part,'TIGER Disco',m,self.pr,rest_envelope)
        self.assertEqual(ids(self.pr['sustained_flags']),{1,2,3})
        self.assertEqual(bad,[]);self.assertTrue(report)
        self.assertTrue(np.allclose(y[:150*HOP],self.y[:150*HOP],atol=1/32767))
        self.assertTrue(np.allclose(y[650*HOP:],self.y[650*HOP:],atol=1/32767))
        self.assertTrue(all(list(phones.values())==[['uw']] for phones,caps in m.calls))
        self.assertTrue(np.max(np.abs(y))<.9)
    def test_no_hum_substitution_for_other_voice(self):
        m=Model();y,bad,report=repair_part(self.y,self.part,'Kiiro Soft',m,self.pr,rest_envelope)
        self.assertEqual(ids(bad),{1,2,3});self.assertEqual(report,[]);self.assertEqual(m.calls,[]);self.assertTrue(np.array_equal(y,self.y))
    def test_failed_native_hum_keeps_old(self):
        m=Model(True);y,bad,report=repair_part(self.y,self.part,'TIGER Disco',m,self.pr,rest_envelope)
        self.assertEqual(ids(bad),{1,2,3});self.assertEqual(report,[]);self.assertTrue(np.array_equal(y,self.y))
    def test_transition_cap_preserves_phones(self):
        p={'part':'T1','syllables':[syllable(['ah','t'],[(50,150,60)]),syllable(['aa'],[(150,230,62)])]}
        y=np.zeros(280*HOP,np.float32);y[150*HOP:230*HOP]=tone(150,230,62)
        pr={'sustained_flags':scan(y,p),'gain':1.0};m=Model()
        result,bad,report=repair_part(y,p,'Kiiro Soft',m,pr,rest_envelope)
        self.assertEqual(bad,[]);self.assertEqual(report[0]['kind'],'native-consonant-cap')
        self.assertEqual(m.calls[0][0]['syllable0'],['ah','t'])
        self.assertTrue(m.calls[0][1]);self.assertEqual(len(result),len(y))
    def test_single_vowel_followed_by_contiguous_consonant_can_be_repaired(self):
        a=syllable(['ax'],[(50,97,60)])
        b=syllable(['k','aa'],[(97,160,62)]);b['nucleus']=1
        p={'part':'B2','syllables':[a,b]}
        y=np.zeros(200*HOP,np.float32);y[97*HOP:160*HOP]=tone(97,160,62)
        pr={'sustained_flags':scan(y,p),'gain':1.0};m=Model()
        result,bad,report=repair_part(y,p,'Alex Floarea Awaken',m,pr,rest_envelope)
        self.assertEqual(bad,[]);self.assertEqual(report[0]['kind'],'native-consonant-cap')
        self.assertEqual(m.calls[0][0]['syllable0'],['ax'])
        self.assertEqual(m.calls[0][0]['syllable1'],['k','aa'])
        self.assertTrue(m.calls[0][1])
    def test_context_variant_can_repair_lone_vowel_without_changing_phones(self):
        p={'part':'B2','syllables':[syllable(['aa'],[(50,120,60)]),syllable(['aa'],[(160,230,62)])]}
        y=np.zeros(280*HOP,np.float32);y[160*HOP:230*HOP]=tone(160,230,62)
        pr={'sustained_flags':scan(y,p),'gain':1.0};m=Model()
        result,bad,report=repair_part(y,p,'Alex Floarea Awaken',m,pr,rest_envelope,context_only=True)
        self.assertEqual(bad,[]);self.assertEqual(report[0]['kind'],'native-context-window')
        self.assertEqual(report[0]['context']['patch_frames'],[50,120])
        self.assertTrue(all(caps is None and phones['syllable0']==['aa'] for phones,caps in m.calls))
        self.assertTrue(np.allclose(result[:50*HOP],y[:50*HOP],atol=1/32767))
        self.assertTrue(np.allclose(result[120*HOP:],y[120*HOP:],atol=1/32767))
    def test_context_variant_failed_keeps_original_and_is_bounded(self):
        p={'part':'B2','syllables':[syllable(['aa'],[(50,120,60)]),syllable(['aa'],[(120,190,62)])]}
        y=np.zeros(240*HOP,np.float32);pr={'sustained_flags':scan(y,p),'gain':1.0};m=Model(True)
        result,bad,report=repair_part(y,p,'Alex Floarea Awaken',m,pr,rest_envelope,max_transition_attempts=1,context_only=True)
        self.assertEqual(report,[]);self.assertEqual(bad,pr['sustained_flags']);self.assertEqual(len(m.calls),1);self.assertTrue(np.array_equal(result,y))
    def test_invalid_prior_report_rejected(self):
        with self.assertRaises(ValueError):repair_part(self.y,self.part,'TIGER Disco',Model(),{'sustained_flags':[],'gain':1},rest_envelope)
    def test_score_rest_inside_hum_context_rejected(self):
        with self.assertRaises(ValueError):
            clipped_notes([{'start':0,'end':10/FPS,'pitch':60},{'start':11/FPS,'end':20/FPS,'pitch':60}],0,20)
    def test_splice_peak_limit(self):
        with self.assertRaises(ValueError):splice(np.zeros(100),0,100,np.ones(100),8)

if __name__=='__main__':unittest.main()

