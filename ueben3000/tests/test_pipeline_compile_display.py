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
 def test_explicit_same_voice_merge_preserves_separate_source_rhythm(self):
  from pipeline_compile import canonicalize
  from pipeline_notation import reviewed_rest
  import copy
  p=self.p;j=self.job;layout=dependency(p,j,'layout');verified=dependency(p,j,'verify')
  layout['manifest']['lanes'].append({'lane':'Asub','part':'A2','label':'Alto lower','written_to_sounding_octaves':0})
  for ch in layout['chunks']:ch['spec']['lanes'].append('Asub')
  verified['layout_sha']=digest(layout)
  for idx,ch in enumerate(verified['chunks']):
   ch['spec']['lanes'].append('Asub')
   bar=ch['agreed']['bars'][0];a=next(l for l in bar['lanes'] if l['lane']=='A')
   if idx==0:a['events'][0]['p']=['C4','E4'];extra=reviewed_rest(ch['spec']['bars'][0])
   else:extra=[{'p':['C4'],'n':2,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False},{'p':[],'n':2,'d':1,'l':None,'sy':None,'ts':[],'te':[],'u':False}]
   bar['lanes'].append({'lane':'Asub','events':extra})
  assign={'A':{'voices':[{'lane':'A1','part':'A1','label':'Alto upper'},{'lane':'Asub','part':'A2','label':'Alto lower'}],'events':{'1:0':[{'pitch':'E4','tie_start':False,'tie_stop':False},{'pitch':'C4','tie_start':False,'tie_stop':False}],'2:0':[{'pitch':'E4','tie_start':False,'tie_stop':False},{'pitch':None,'tie_start':False,'tie_stop':False}]}}}
  with self.assertRaisesRegex(ValueError,'explicit source merge'):canonicalize(layout,verified,assign)
  _,_,parsed=canonicalize(layout,verified,assign,{'A2':['A','Asub']})
  self.assertEqual(len(parsed['parts']),5);a2=next(x for x in parsed['parts'] if x['part']=='A2')
  self.assertEqual([(n['q_start'],n['q_duration']) for n in a2['notes']],[('0','4'),('4','2')])
  broken=copy.deepcopy(verified);broken['chunks'][0]['agreed']['bars'][0]['lanes'][-1]['events']=[{'p':['C4'],'n':4,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False}]
  with self.assertRaisesRegex(ValueError,'overlapping source notes'):canonicalize(layout,broken,assign,{'A2':['A','Asub']})
 def test_pronunciation_hold_includes_locked_inventory_and_repairs_bad_token(self):
  p=self.p;j=self.job;claim=p.claim(stages=['compile']);can=prepare_canonical(p,claim)
  inv=({'en/l','en/aa','l','aa'},{'en':1});dic={n:{'la':['en/l','en/aa']} for n in prep.MANIFEST['assignments'].values()}
  def correction(row,item):
   a=p.put_artifact(encoded(item));c=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':row['id'],'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(row['id'],c);return a
  with patch.object(prep,'inventory',return_value=inv),patch.object(prep,'dictionaries',return_value=dic):
   do_compile(p,claim,self.f.root);row=p.pending_reviews()[0];evidence=json.loads(p.artifact(row['evidence_sha']).read_text())
   inventory=next(json.loads(p.artifact(h).read_text()) for h in evidence['artifacts'] if json.loads(p.artifact(h).read_text()).get('format')=='ueben-locked-pronunciation-inventory-1')
   self.assertTrue(all('en/aa' in v['tokens'] for v in inventory['models'].values()))
   request={'format':'ueben-pronunciation-inventory-request-1','source_sha':self.f.sha,'canonical_sha':digest(can),'method':'request-locked-inventory'}
   correction(row,request);do_compile(p,p.claim(stages=['compile']),self.f.root);row=p.pending_reviews()[0]
   parsed=json.loads(p.artifact(can['parsed_sha']).read_text());data={'format':'ueben-reviewed-pronunciations-1','source_sha':self.f.sha,'canonical_sha':digest(can),'profile_sha':digest(native_profile()),'method':'independent-pronunciation-review','pronunciations':{n['id']:{'language':'en','confirmed':True,'phonemes':['en/l','en/aa'],'nucleus':1} for part in parsed['parts'] for n in part['notes']}}
   key=next(iter(data['pronunciations']));data['pronunciations'][key]['phonemes']=['unavailable']
   old=correction(row,data);do_compile(p,p.claim(stages=['compile']),self.f.root)
   self.assertEqual(p.stage(j,'compile')['state'],'held');self.assertEqual(p.db.execute('SELECT artifact_sha FROM rejected_pronunciations').fetchone()[0],old)
   row=p.pending_reviews()[0];data['pronunciations'][key]['phonemes']=['en/l','en/aa'];correction(row,data);do_compile(p,p.claim(stages=['compile']),self.f.root)
   self.assertEqual(p.stage(j,'compile')['state'],'done')
if __name__=='__main__':unittest.main()
