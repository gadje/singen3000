"""Original synthetic technical fixtures only; no model weights or scores.

The fake predictors make the actual D3 math and worker routing testable without
claiming acoustic or model-quality validation.
"""
import contextlib
import importlib.util
import json
from pathlib import Path
import math
import sys
import tempfile
import unittest
from unittest.mock import patch
import types
import numpy as np

ROOT=Path(__file__).resolve().parents[1]
sys.path[:0]=[str(ROOT),str(ROOT/'runtime')]
import job_format as jf
import native_render as nr
import render_job
import worker
from rest_cleanup import rest_envelope
from native_integrity import entry_hash
import zipfile

manifest=json.loads((ROOT/'runtime/runtime-manifest.json').read_text())
profile=json.loads((ROOT/'runtime/synthesis-quality.json').read_text())
assignments=manifest['assignments']
versions={v['voice']:v['version'] for v in manifest['voices']}

class FakePredictor:
    def __init__(self,kind):
        self.kind=kind;self.ph={'SP':0,'l':1,'aa':2};self.langs={};self.speaker='fake'
        self.model=object();self.calls=0
    def encode(self,raw,feed):return dict(feed)
    def speaker_feed(self,n):return {}
    def run(self,model,feed):
        self.calls+=1
        if self.kind=='duration':
            length=int(feed['word_div'].sum())
            return {'ph_dur_pred':np.arange(1,length+1,dtype=float)*2}
        return {'pitch_pred':feed['pitch']+np.float32(.4)}

class FakeVariance:
    def __init__(self,voice):
        self.names=profile['variance']['model_parameters'][voice]
        self.ph={'SP':0,'l':1,'aa':2};self.lang={};self.files={'fake-variance':'0'*64} if self.names else {}
    def synth(self,phones,durations,f0,steps):
        self.last=(phones,durations,f0.copy(),steps);values={k:np.full((1,len(f0)),-.75,np.float32) for k in self.names}
        return values,{'variance_predictor_calls':int(bool(self.names)),'variance_parameters':self.names}

class FakeVoice:
    sr=44100;hop=512;ph={'SP':0,'l':1,'aa':2};langs={}
    def __init__(self,name):
        self.name=name;self.version=versions[name]
    def synth(self,phones,durations,f0,langs,steps,controls):
        self.captured=(phones,durations,f0.copy(),steps,controls)
        phase=np.cumsum(2*np.pi*np.repeat(f0,self.hop)/self.sr)
        amp=.11+list(versions).index(self.name)*.007
        return (amp*np.sin(phase)*(np.repeat(f0,self.hop)>0)).astype(np.float32)

fake_renderer=types.SimpleNamespace(ASSIGNMENTS=assignments)
with patch.dict(sys.modules,{'renderer':fake_renderer}):
    spec=importlib.util.spec_from_file_location('d3_native_test',ROOT/'runtime/d3_native.py')
    core=importlib.util.module_from_spec(spec);spec.loader.exec_module(core)

def model(name):
    result=core.D3.__new__(core.D3);result.v=FakeVoice(name);result.fps=nr.FPS
    result.dur=FakePredictor('duration');result.pitch=FakePredictor('pitch');result.variance=FakeVariance(name)
    return result

def part(role='S1',midi=62,long=86):
    return {'part':role,'syllables':[{'phonemes':['l','aa'],'nucleus':1,'language':'en','notes':[{'start_frame':18,'end_frame':18+long,'midi':midi}]},{'phonemes':['l','aa'],'nucleus':1,'language':'en','notes':[{'start_frame':18+long,'end_frame':18+2*long,'midi':midi+2}]}]}

class Native(unittest.TestCase):
    def test_native_math_all_five(self):
        for role in ('S1','S2','A2','T','B'):
            name=assignments[role];m=model(name)
            syllables,phones=nr.prepare(part(role,62 if role in ('S1','S2','A2') else 50))
            audio,x,q=m.synth(syllables,phones)
            self.assertEqual((m.dur.calls,m.pitch.calls),(1,1))
            self.assertEqual(q['variance_predictor_calls'],int(bool(m.variance.names)))
            self.assertEqual(q['duration_predictor_calls'],1)
            raw,durations,f0,steps,controls=m.v.captured
            self.assertEqual(set(controls),set(m.variance.names))
            self.assertTrue(all(np.all(c==-.75) for c in controls.values()))
            self.assertEqual(steps,20);self.assertEqual(sum(durations)*512,len(audio))
            first=round(syllables[0]['start']*nr.FPS)-q['start_frame']
            midi=syllables[0]['notes'][0]['pitch']
            self.assertAlmostEqual(69+12*math.log2(f0[first+40]/440),midi+.2,places=3)
            self.assertGreaterEqual(69+12*math.log2(f0[first]/440),midi+.39)

    def test_long_context_fits_and_covers(self):
        group=[]
        for i in range(75):
            group.append({'start':i*.9,'end':(i+1)*.9})
        ranges=nr.windows(group,[i*3.6 for i in range(20)])
        self.assertGreater(len(ranges),1)
        self.assertEqual([j for i,k,lo,hi in ranges for j in range(i,k)],list(range(len(group))))
        self.assertTrue(all(group[hi-1]['end']-group[lo]['start']<=35 for _,_,lo,hi in ranges))
        self.assertTrue(all(lo<=i<k<=hi for i,k,lo,hi in ranges))

    def test_rest_mask_and_gain(self):
        p=part();p['syllables'][1]['notes'][0].update(start_frame=180,end_frame=266)
        m=model(assignments[p['part']]);y,qa,peak,gain,level=nr.render_part(m,p,320*512,[0,3.7],rest_envelope)
        self.assertEqual(len(y),320*512)
        self.assertEqual(len(qa),2)
        self.assertTrue(np.all(y[140*512:145*512]==0))
        self.assertLessEqual(np.max(abs(y)),.86+1e-6)

    def test_native_worker_entry_all_five(self):
        roles=('S1','S2','A2','T','B')
        job={'schema_version':2,'synthesis_profile':jf.PROFILE,'source_sha256':'0'*64,
             'title':'Synthetic test','score_verified':True,'render_permission_confirmed':True,'reviewed_by':'fixture',
             'sample_rate':44100,'hop_size':512,'frames_total':208,'bar_frames':[0,208],
             'parts':[part(r,62 if r in ('S1','S2','A2') else 50) for r in roles]}
        fake_integrity=types.SimpleNamespace(verify=lambda runtime:{'fake-native-fixture':'0'*64})
        fake_core=types.SimpleNamespace(D3=model,r=fake_renderer)
        oldpath=list(sys.path)
        with tempfile.TemporaryDirectory() as t:
            tmp=Path(t);runtime=tmp/'runtime';runtime.mkdir();out=tmp/'out';out.mkdir()
            (runtime/'synthesis-quality.json').write_text(json.dumps(profile))
            payload=tmp/'job.json';payload.write_text(json.dumps(job))
            with patch.dict(sys.modules,{'native_integrity':fake_integrity,'d3_native':fake_core}):
                try:render_job.main(runtime,payload,out)
                finally:sys.path[:]=oldpath
            report=worker.check_output(out,job,jf.job_id(job))
            self.assertEqual(len(report['parts']),5)
            self.assertEqual(sum(p['checked_sustained_runs'] for p in report['parts']),10)
            # Keep reviewable candidates privately, but never approve/package flagged notes.
            report['parts'][0]['sustained_flags']=[{'note_index':0,'reason':'pitch-or-periodicity'}]
            (out/'report.json').write_text(json.dumps(report))
            self.assertEqual(len(worker.check_output(out,job,jf.job_id(job),allow_review_flags=True)['parts'][0]['sustained_flags']),1)
            with self.assertRaisesRegex(ValueError,'Unresolved sustained-note review flags'):worker.check_output(out,job,jf.job_id(job))
            report['parts'][0]['sustained_flags']=[{'note_index':1000,'reason':'pitch-or-periodicity'}]
            (out/'report.json').write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError,'Invalid sustained-note review report'):worker.check_output(out,job,jf.job_id(job),allow_review_flags=True)
            report['parts'][0]['sustained_flags']=[]
            # Missing native controls must be rejected even if the PCM hash is valid.
            report['parts'][0]['native'][0]['variance_predictor_calls']=0
            (out/'report.json').write_text(json.dumps(report))
            with self.assertRaisesRegex(ValueError,'native prediction'):worker.check_output(out,job,jf.job_id(job))

    def test_missing_native_input(self):
        p=part();p['syllables'][0]['language']='de'
        j={'schema_version':2,'synthesis_profile':jf.PROFILE,'source_sha256':'0'*64,
           'title':'Synthetic','score_verified':True,'render_permission_confirmed':True,'reviewed_by':'test',
           'sample_rate':44100,'hop_size':512,'frames_total':208,'bar_frames':[0,208],'parts':[p]}
        with self.assertRaisesRegex(ValueError,'English'):jf.require_native(j)

    def test_archive_duplicate_rejected(self):
        with tempfile.TemporaryDirectory() as t:
            path=Path(t)/'fixture.zip'
            with zipfile.ZipFile(path,'w') as archive:archive.writestr('model.onnx',b'synthetic')
            with zipfile.ZipFile(path) as a:
                self.assertEqual(len(entry_hash(a,'model.onnx')),64)
                with self.assertRaises(ValueError):entry_hash(a,'absent.onnx')

if __name__=='__main__':unittest.main()
