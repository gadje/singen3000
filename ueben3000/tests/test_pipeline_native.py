"""Private original technical fixtures, mocked locked model inventory only.
No neural synthesis or external service is represented by these unit tests."""
import json,unittest,hashlib,time
from pathlib import Path
from unittest.mock import patch
import numpy as np
from scipy.io.wavfile import write
from pipeline_intake import encoded
from pipeline_notation import dependency
from pipeline_compile import prepare_canonical,do_compile,native_profile
from pipeline_display import do_display
from pipeline_native import do_render,do_audio_qa,do_package,short_ok,pcm_check
from pipeline_runner import Runner
from pipeline import digest
from job_format import note_grid
import worker,score_prepare as prep
import test_pipeline_compile_display as f

class Native(unittest.TestCase):
 def setUp(self):
  self.f=f.CompileDisplay('test_compile_scope_and_hold_then_exact_correction')
  # Fixture explicitly authorizes distribution of its own original PDF.
  orig=f.fixtures.NotationPipeline.setUp
  def setup(instance):
   instance.distribution_permission=True;orig(instance)
  with patch.object(f.fixtures.NotationPipeline,'setUp',setup):self.f.setUp()
  self.p=p=self.f.p;self.job=j=self.f.job;self.root=self.f.f.root/'native';claim=p.claim(stages=['compile']);can=prepare_canonical(p,claim)
  parsed=json.loads(p.artifact(can['parsed_sha']).read_text());data={'format':'ueben-reviewed-pronunciations-1','source_sha':self.f.f.sha,'canonical_sha':digest(can),'profile_sha':digest(native_profile()),'method':'independent-pronunciation-review','pronunciations':{n['id']:{'language':'en','confirmed':True,'phonemes':['en/l','en/aa'],'nucleus':1} for part in parsed['parts'] for n in part['notes']}}
  options={}
  if getattr(self,'variable_timing',False):
   plan={'format':'ueben-reviewed-performance-timing-1','source_sha':self.f.f.sha,'canonical_sha':digest(can),'method':'independent-visual-performance-review','anchors':[[str(i),t] for i,t in enumerate(['0','1/2','13/10','19/10','12/5','16/5','21/5','53/10','32/5'])],'beat_positions':[str(i) for i in range(8)]}
   options={'timing_sha':p.put_artifact(encoded(plan)),'require_timing_review':True}
  with patch.object(prep,'inventory',return_value=({'en/l','en/aa'},{'en':1})),patch.object(prep,'dictionaries',return_value={n:{} for n in prep.MANIFEST['assignments'].values()}):do_compile(p,claim,self.root/'runtime'/'models',pron_sha=p.put_artifact(encoded(data)),**options)
  c=dependency(p,j,'compile');self.native=json.loads(p.artifact(c['native_job_sha']).read_text());self.ident=c['native_job_id'];l=dependency(p,j,'layout')
  g={'format':'ueben-display-geometry-1','source_sha':self.f.f.sha,'layout_sha':digest(l),'method':'independent-visual-source-review','systems':[{'crop_sha':x['crop_sha'],'bars':[b['bar'] for b in x['spec']['bars']],'bar_positions':[.1,.9]} for x in l['chunks']]};do_display(p,p.claim(stages=['display']),p.put_artifact(encoded(g)))
  self.db=worker.connect(self.root);worker.enqueue(self.db,self.native);self.output=self.root/'outputs'/'synthetic';self.output.mkdir(parents=True)
  profile=json.loads((Path(__file__).resolve().parents[1]/'runtime/synthesis-quality.json').read_text());reports=[];sr=self.native['sample_rate'];hop=self.native['hop_size'];total=self.native['frames_total']*hop
  for part in self.native['parts']:
   role=part['part'];name=prep.MANIFEST['assignments'][role];params=profile['variance']['model_parameters'][name];x=np.zeros(total,dtype=np.int16);notes=note_grid(part)
   for n in notes:
    a=n['start_frame']*hop;b=n['end_frame']*hop;x[a:b]=np.rint(.08*32767*np.sin(2*np.pi*440*2**((n['midi']-69)/12)*np.arange(b-a)/sr)).astype(np.int16)
   wav=self.output/(role+'.wav');write(wav,sr,x);sha=hashlib.sha256(wav.read_bytes()).hexdigest()
   reports.append({'part':role,'file':wav.name,'voice':name,'version':next(v['version'] for v in prep.MANIFEST['voices'] if v['voice']==name),'samples':total,'sha256':sha,'checked_sustained_runs':len(notes),'short_runs_requiring_review':0,'sustained_flags':[],'score_aware_rest_cleanup':True,'native_duration_model_speaker':'fixture','native_pitch_model_speaker':'fixture','variance_file_sha256':{'fixture':'0'*64} if params else {},'native':[{'duration_predictor_calls':1,'pitch_predictor_calls':1,'variance_predictor_calls':int(bool(params)),'variance_parameters':params}]})
  self.report={'schema_version':2,'synthesis_profile':self.native['synthesis_profile'],'job_id':self.ident,'sample_rate':sr,'samples_per_part':total,'native_model_fingerprints':{'test-only':'0'*64},'parts':reports};(self.output/'report.json').write_text(json.dumps(self.report))
  with self.db:self.db.execute("UPDATE jobs SET state='Needs review',output=? WHERE id=?",(str(self.output.relative_to(self.root)),self.ident))
 def tearDown(self):self.db.close();self.f.tearDown()
 def test_adopt_exact_native_after_lease_loss_and_package(self):
  c=self.p.claim(stages=['render']);self.p.db.execute("UPDATE pipeline_stage SET expires=0 WHERE job=? AND stage='render'",(self.job,));self.p.expire()
  with patch('runtime.native_integrity.verify',return_value={'test-only':'0'*64}),patch('worker.render',side_effect=AssertionError('Must not rerender')):
   Runner(self.p,self.root).reconcile_render(self.job)
  self.assertEqual(self.p.stage(self.job,'render')['state'],'done')
  ret=Runner(self.p,self.root).run_one(['audio_qa']);self.assertEqual(ret['state'],'done')
  ret=Runner(self.p,self.root).run_one(['package']);self.assertEqual(ret['state'],'done')
  a=dependency(self.p,self.job,'package');self.assertEqual(len([s for s in a['assets'] if s.endswith('.mp3')]),4);self.assertEqual(self.p.stage(self.job,'stage_player')['state'],'pending')
 def test_fingerprint_mismatch_cannot_complete(self):
  c=self.p.claim(stages=['render'])
  with patch('runtime.native_integrity.verify',return_value={'different':'f'*64}),self.assertRaisesRegex(ValueError,'fingerprint'):do_render(self.p,c,self.root)
  self.assertEqual(self.p.stage(self.job,'render')['state'],'running')
 def test_short_checks_real_signal_and_silence(self):
  sr=44100;t=np.arange(18*512)/sr;self.assertTrue(short_ok(.06*np.sin(2*np.pi*440*t),440,sr));self.assertFalse(short_ok(np.zeros_like(t),440,sr));self.assertFalse(short_ok(.06*np.sin(2*np.pi*330*t),440,sr));self.assertFalse(short_ok(.06*np.sin(2*np.pi*440*t[:100]),70,sr))
if __name__=='__main__':unittest.main()
