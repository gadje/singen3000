import json,unittest
from unittest.mock import patch
from pipeline import digest
from pipeline_intake import encoded
from pipeline_notation import do_transcribe,do_verify,dependency
from pipeline_compile import native_profile,prepare_canonical,do_compile
from pipeline_display import do_display,materialize_layout
import score_prepare as prep
import test_pipeline_notation as fixtures

class CompileDisplay(unittest.TestCase):
 def setUp(self):
  self.f=fixtures.NotationPipeline('test_localizes_only_disagreement_and_keeps_draft_unverified');self.f.profile_sha=digest(native_profile());self.f.setUp()
  f=self.f;p=self.p=f.p;self.job=f.job
  do_transcribe(p,f.claim,f.provider('journal',disagree=False,chordal=self._testMethodName=='test_divisi_then_pronunciation_reviews_resume'));d=dependency(p,self.job,'transcribe');l=dependency(p,self.job,'layout')
  r=p.put_artifact(encoded({'format':'ueben-independent-notation-reference-1','source_sha':f.sha,'layout_sha':digest(l),'method':'independent-visual-source-review','readings':[{'spec':c['spec'],'draft':c['agreed']} for c in d['chunks']]}));do_verify(p,p.claim(stages=['verify']),r)
 def tearDown(self):self.f.tearDown()
 def test_compile_scope_and_hold_then_exact_correction(self):
  p=self.p;claim=p.claim(stages=['compile']);can=prepare_canonical(p,claim)
  inv=({'en/l','en/aa','l','aa'},{'en':1});dic={n:{'la':['en/l','en/aa']} for n in prep.MANIFEST['assignments'].values()}
  with patch.object(prep,'inventory',return_value=inv),patch.object(prep,'dictionaries',return_value=dic):
   issue=do_compile(p,claim,self.f.root);row=p.pending_reviews()[0];self.assertEqual(row['id'],issue);self.assertEqual(p.stage(self.job,'compile')['state'],'held')
   parsed=json.loads(p.artifact(can['parsed_sha']).read_text());data={'format':'ueben-reviewed-pronunciations-1','source_sha':self.f.sha,'canonical_sha':digest(can),'profile_sha':digest(native_profile()),'method':'independent-pronunciation-review','pronunciations':{n['id']:{'language':'en','confirmed':True,'phonemes':['en/l','en/aa'],'nucleus':1} for part in parsed['parts'] for n in part['notes']}}
   a=p.put_artifact(encoded(data));correction=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(issue,correction)
   do_compile(p,p.claim(stages=['compile']),self.f.root);out=dependency(p,self.job,'compile');job=json.loads(p.artifact(out['native_job_sha']).read_text());self.assertEqual(len(job['parts']),4);self.assertEqual(sum(len(s['notes']) for part in job['parts'] for s in part['syllables']),8)
 def test_divisi_then_pronunciation_reviews_resume(self):
  p=self.p;j=self.job;claim=p.claim(stages=['compile']);verified=dependency(p,j,'verify')
  issue=do_compile(p,claim,self.f.root);row=p.pending_reviews()[0];self.assertEqual(row['id'],issue)
  self.assertEqual(p.stage(j,'compile')['state'],'held')
  assign={'S':{'voices':[{'lane':'S1','part':'S1','label':'S1'},{'lane':'S2','part':'S2','label':'S2'}],'events':{f'{i}:0':[{'pitch':'E5','tie_start':False,'tie_stop':False},{'pitch':'C5','tie_start':False,'tie_stop':False}] for i in [1,2]}}}
  data={'format':'ueben-verified-divisi-assignments-1','source_sha':self.f.sha,'verified_sha':digest(verified),'assignments':assign,'method':'independent-visual-source-review'}
  a=p.put_artifact(encoded(data));c=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(issue,c)
  claim=p.claim(stages=['compile']);can=prepare_canonical(p,claim,a)
  inv=({'en/l','en/aa','l','aa'},{'en':1});dic={n:{'la':['en/l','en/aa']} for n in prep.MANIFEST['assignments'].values()}
  with patch.object(prep,'inventory',return_value=inv),patch.object(prep,'dictionaries',return_value=dic):
   issue=do_compile(p,claim,self.f.root);row=p.pending_reviews()[0];self.assertEqual(row['id'],issue)
   self.assertEqual(p.stage(j,'compile')['state'],'held')
   parsed=json.loads(p.artifact(can['parsed_sha']).read_text());data={'format':'ueben-reviewed-pronunciations-1','source_sha':self.f.sha,'canonical_sha':digest(can),'profile_sha':digest(native_profile()),'method':'independent-pronunciation-review','pronunciations':{n['id']:{'language':'en','confirmed':True,'phonemes':['en/l','en/aa'],'nucleus':1} for part in parsed['parts'] for n in part['notes']}}
   a=p.put_artifact(encoded(data));c=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(issue,c)
   do_compile(p,p.claim(stages=['compile']),self.f.root);out=dependency(p,j,'compile');job=json.loads(p.artifact(out['native_job_sha']).read_text());self.assertEqual(len(job['parts']),5)
 def test_display_rejects_wrong_crop_and_keeps_rights_separate(self):
  p=self.p;c=p.claim(stages=['display']);l=dependency(p,self.job,'layout');g={'format':'ueben-display-geometry-1','source_sha':self.f.sha,'layout_sha':digest(l),'method':'independent-visual-source-review','systems':[{'crop_sha':x['crop_sha'],'bars':[b['bar'] for b in x['spec']['bars']],'bar_positions':[.1,.9]} for x in l['chunks']]}
  g['systems'][0]['crop_sha']=g['systems'][1]['crop_sha'];a=p.put_artifact(encoded(g))
  with self.assertRaisesRegex(ValueError,'crop'):do_display(p,c,a)
  g['systems'][0]['crop_sha']=l['chunks'][0]['crop_sha'];do_display(p,c,p.put_artifact(encoded(g)));self.assertEqual(p.stage(self.job,'display')['state'],'done')
  with self.assertRaisesRegex(ValueError,'distribution'):materialize_layout(p,self.job,self.f.root/'layout')
  private=materialize_layout(p,self.job,self.f.root/'private-layout',private_preview=True);proof=json.loads(private.read_text());self.assertIs(proof['distribution_permission_confirmed'],False);self.assertIs(proof['private_preview_permission_confirmed'],True)
  from package_player import layout_images
  with self.assertRaises(ValueError):layout_images(private,self.f.sha,len(l['manifest']['bars']))
  layout_images(private,self.f.sha,len(l['manifest']['bars']),private_preview=True)
 def test_timing_review_then_pronunciation_and_exact_native_grid(self):
  p=self.p;j=self.job;claim=p.claim(stages=['compile']);can=prepare_canonical(p,claim)
  parsed=json.loads(p.artifact(can['parsed_sha']).read_text())
  issue=do_compile(p,claim,self.f.root,require_timing_review=True);row=p.pending_reviews()[0]
  self.assertEqual(row['id'],issue);self.assertEqual(p.stage(j,'compile')['state'],'held')
  plan={'format':'ueben-reviewed-performance-timing-1','source_sha':self.f.sha,'canonical_sha':digest(can),'method':'independent-visual-performance-review','anchors':[[str(i),str(i if i<=4 else 4+2*(i-4))] for i in range(9)],'beat_positions':[str(i) for i in range(8)]}
  a=p.put_artifact(encoded(plan));c=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(issue,c)
  inv=({'en/l','en/aa','l','aa'},{'en':1});dic={n:{'la':['en/l','en/aa']} for n in prep.MANIFEST['assignments'].values()}
  with patch.object(prep,'inventory',return_value=inv),patch.object(prep,'dictionaries',return_value=dic):
   issue=do_compile(p,p.claim(stages=['compile']),self.f.root,require_timing_review=True);row=p.pending_reviews()[0];self.assertEqual(row['id'],issue)
   data={'format':'ueben-reviewed-pronunciations-1','source_sha':self.f.sha,'canonical_sha':digest(can),'profile_sha':digest(native_profile()),'method':'independent-pronunciation-review','pronunciations':{n['id']:{'language':'en','confirmed':True,'phonemes':['en/l','en/aa'],'nucleus':1} for part in parsed['parts'] for n in part['notes']}}
   a2=p.put_artifact(encoded(data));c2=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a2}));p.resolve(issue,c2)
   do_compile(p,p.claim(stages=['compile']),self.f.root,require_timing_review=True);out=dependency(p,j,'compile');job=json.loads(p.artifact(out['native_job_sha']).read_text());metadata=json.loads(p.artifact(out['metadata_sha']).read_text())
   self.assertEqual(out['performance_timing_sha'],a);self.assertEqual(metadata['starts'],[0.,4.,12.]);self.assertEqual(metadata['beatTimes'],[0.,1.,2.,3.,4.,6.,8.,10.]);self.assertEqual(job['frames_total'],round(12*44100/512))
   proof=json.loads(p.artifact(job['review_sha256']).read_text());self.assertEqual(proof['performance_timing_sha'],a)
if __name__=='__main__':unittest.main()
