import datetime,json,tempfile,unittest
from pathlib import Path
from pipeline import Pipeline,digest
from pipeline_intake import admit,encoded,do_source,do_rights,attach_rights
from pipeline_notation import do_layout_from_manifest,do_layout_propose,do_layout,do_transcribe,do_verify,dependency
from gpt_provider import OpenAIProvider
from gpt_notation import SOL,ASTRA
from test_gpt_score import fixture,manifest
from gpt_real_benchmark import norm

def response(draft):return {'status':'completed','usage':{'input_tokens':1000,'output_tokens':200},'output':[{'type':'message','content':[{'type':'output_text','text':json.dumps(draft)}]}]}
class NotationPipeline(unittest.TestCase):
 def setUp(self):
  self.temp=tempfile.TemporaryDirectory();self.root=Path(self.temp.name);self.p=Pipeline(self.root/'ledger');source=self.root/'original.pdf';fixture(source);self.m=manifest(source);raw=source.read_bytes();self.sha=self.m['source_sha256'];o={'provider':'library','locator':'original-technical-fixture','version':'1'}
  access=self.p.put_artifact(encoded({'format':'ueben-source-access-1','source_sha':self.sha,'origin':o,'authorized_source':True,'purpose':'private-rehearsal-preparation'}));self.job=admit(self.p,raw,o,access,getattr(self,'profile_sha','a'*64))[0];do_source(self.p,self.p.claim(stages=['source']))
  rs={'private_render_permission':True,'allow_remote_transcription':True,'distribution_permission':getattr(self,'distribution_permission',False)};eh=self.p.put_artifact(encoded({'format':'ueben-permission-evidence-1','source_sha':self.sha,**rs}));rh=self.p.put_artifact(encoded({'format':'ueben-rights-1','source_sha':self.sha,**rs,'permission_evidence_sha':eh}));attach_rights(self.p,self.job,rh);do_rights(self.p,self.p.claim(stages=['rights']))
  bands={'S':[500,2400],'A':[2500,4700],'T':[4800,7100],'B':[7200,9700]};g=[None,None] if self._testMethodName=='test_fresh_staff_geometry_on_demand' else [[bands,bands],[bands,bands]];roles=['music'];proof=self.p.put_artifact(encoded({'format':'ueben-layout-evidence-1','source_sha':self.sha,'manifest_sha':digest(self.m),'page_roles_sha':digest(roles),'staff_bands_sha':digest(g),'method':'verified-existing-source-or-independent-visual-review'}));scope=self.p.put_artifact(encoded({'format':'ueben-layout-reviewed-1','source_sha':self.sha,'manifest':self.m,'page_roles':roles,'staff_bands':g,'scope_evidence_sha':proof}))
  if self._testMethodName not in ('test_fresh_page_proposal','test_page_correction_retains_paid_passes'):do_layout_from_manifest(self.p,self.p.claim(stages=['layout']),scope)
  self.claim=self.p.claim(stages=['layout'] if self._testMethodName in ('test_fresh_page_proposal','test_page_correction_retains_paid_passes') else ['transcribe']);self.p.set_budget(datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m'),1_000_000,1_000_000);self.calls=[];self.sol_count={}
 def tearDown(self):self.p.close();self.temp.cleanup()
 def provider(self,name,disagree=True,fail_local=False,chordal=False,polyphonic=False):
  def mock(path,body):
   if path=='/input_tokens':return {'input_tokens':1000}
   spec=json.loads(body['input'][1]['content'][0]['text'].split('Inspect this exact source scope: ',1)[1]);model=body['model']
   if 'previous_meter' in spec:
    self.calls.append((model,'geometry',list(spec['lanes'])));return response({'bands':[{'lane':l,'bounds':v} for l,v in zip(spec['lanes'],([500,2400],[2500,4700],[4800,7100],[7200,9700]))],'issues':[]})
   self.calls.append((model,[b['bar'] for b in spec['bars']],list(spec['lanes'])))
   num=spec['bars'][0]['bar'];idx=(num,model);self.sol_count[idx]=self.sol_count.get(idx,0)+1
   bars=[]
   for b in spec['bars']:
    lanes=[]
    for lane in spec['lanes']:
     pitch={'S':'C5','A':'E4','T':'G4','B':'C3','Bsolo':'G3'}[lane]
     if disagree and model==SOL and num==1 and lane=='S' and self.sol_count[idx]==2:pitch='D5'
     if fail_local and model==ASTRA:pitch='D5' if self.sol_count[idx]==2 else pitch
     lanes.append({'lane':lane,'events':[{'p':[pitch,'E5'] if chordal and lane=='S' else [pitch],'n':4,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False}]})
    if polyphonic and 'Bsolo' in spec['lanes']:
     solo=next(l for l in lanes if l['lane']=='Bsolo')
     solo['events']=[{'p':[],'n':1,'d':1,'l':None,'sy':None,'ts':[],'te':[],'u':False},{'p':['G3'],'n':3,'d':1,'l':'ah','sy':'single','ts':[],'te':[],'u':False}]
    bars.append({'bar':b['bar'],'lanes':lanes})
   issues=[{'bar':1,'lane':'B','detail':'Independent overlapping rhythms cannot be represented in one voice'}] if polyphonic and num==1 and spec['lanes']==list('SATB') else []
   return response({'bars':bars,'issues':issues})
  p=OpenAIProvider(allow_remote=True,budget_usd=1,max_calls=20,max_output_tokens=1024,request=mock);p.bind_pipeline(self.p,self.claim);p.start_journal(self.root/name);return p
 def test_localizes_only_disagreement_and_keeps_draft_unverified(self):
  self.assertIsNone(do_transcribe(self.p,self.claim,self.provider('journal')));self.assertEqual(self.p.stage(self.job,'transcribe')['state'],'done')
  self.assertEqual(self.calls,[(SOL,[1],list('SATB')),(SOL,[1],list('SATB')),(SOL,[2],list('SATB')),(SOL,[2],list('SATB')),(ASTRA,[1],['S']),(ASTRA,[1],['S'])])
  d=dependency(self.p,self.job,'transcribe');self.assertFalse(d['score_verified']);self.assertEqual(len(d['chunks']),2);self.assertEqual(self.p.stage(self.job,'verify')['state'],'pending')
 def test_independent_reference_blocks_mismatch_then_revalidates_dot_correction(self):
  import copy
  do_transcribe(self.p,self.claim,self.provider('journal'));d=dependency(self.p,self.job,'transcribe');layout=dependency(self.p,self.job,'layout');readings=[{'spec':c['spec'],'draft':copy.deepcopy(c['agreed'])} for c in d['chunks']]
  readings[0]['draft']['bars'][0]['lanes'][0]['events'][0]['p']=['D5'];reference=self.p.put_artifact(encoded({'format':'ueben-independent-notation-reference-1','source_sha':self.sha,'layout_sha':digest(layout),'method':'independent-visual-source-review','readings':readings}));claim=self.p.claim(stages=['verify']);issue=do_verify(self.p,claim,reference);self.assertIsNotNone(issue);self.assertEqual(self.p.stage(self.job,'compile')['state'],'pending');self.assertIsNone(self.p.claim(stages=['compile']))
  row=self.p.pending_reviews()[0];ch=layout['chunks'][0];a=self.p.put_artifact(encoded({'format':'ueben-verify-correction-1','source_sha':self.sha,'crop_sha':ch['crop_sha'],'draft':readings[0]['draft'],'method':'independent-visual-source-review','reference_sha':reference}));c=self.p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));self.p.resolve(issue,c);claim=self.p.claim(stages=['verify']);self.assertIsNone(do_verify(self.p,claim,reference));self.assertTrue(dependency(self.p,self.job,'verify')['score_verified']);compile_claim=self.p.claim(stages=['compile']);self.assertIsNotNone(compile_claim)
  from pipeline_compile import prepare_canonical,canonicalize
  canonical=prepare_canonical(self.p,compile_claim);parsed=json.loads(self.p.artifact(canonical['parsed_sha']).read_text());self.assertEqual(parsed['bar_starts_q'],['0','4','8']);self.assertEqual(len(parsed['parts']),4)
  verified=dependency(self.p,self.job,'verify');verified['chunks'][0]['agreed']['bars'][0]['lanes'][0]['events'][0]['p']=['C5','D5']
  with self.assertRaises(ValueError):canonicalize(layout,verified)
  assign={'S':{'voices':[{'lane':'S1','part':'S1','label':'S1'},{'lane':'S2','part':'S2','label':'S2'}],'events':{'1:0':[{'pitch':'D5','tie_start':False,'tie_stop':False},{'pitch':'C5','tie_start':False,'tie_stop':False}],'2:0':[{'pitch':'C5','tie_start':False,'tie_stop':False},{'pitch':'C5','tie_start':False,'tie_stop':False}]}}}
  _,_,parsed=canonicalize(layout,verified,assign);self.assertEqual(len(parsed['parts']),5)
 def test_fresh_page_proposal(self):
  scope={'format':'ueben-layout-scope-1','source_sha256':self.sha,'render_permission_confirmed':True,'title':self.m['title'],'composer':self.m['composer'],'bpm':self.m['bpm'],'lanes':self.m['lanes'],'ignored_source_lanes':[],'first_bar':1};marks=self.m['marks'];ev=self.p.put_artifact(encoded({'format':'ueben-layout-input-evidence-1','source_sha':self.sha,'scope_sha':digest(scope),'marks_sha':digest(marks),'method':'verified-existing-source-or-independent-visual-review'}));sh=self.p.put_artifact(encoded({'format':'ueben-layout-input-1','scope':scope,'marks':marks,'scope_evidence_sha':ev}))
  values={'systems':[{'bbox':[500,1000,4900,8000],'bars':[{'beats':4,'beat_type':4,'quarters_numerator':4,'quarters_denominator':1,'printed_bar':1}]},{'bbox':[4500,1000,9500,8000],'bars':[{'beats':4,'beat_type':4,'quarters_numerator':4,'quarters_denominator':1,'printed_bar':2}]}],'issues':[]}
  def mock(path,body):
   if path=='/input_tokens':return {'input_tokens':1000}
   self.calls.append(body['model']);return response(values)
  provider=OpenAIProvider(allow_remote=True,budget_usd=1,max_calls=10,max_output_tokens=1024,request=mock);provider.bind_pipeline(self.p,self.claim);provider.start_journal(self.root/'layout-journal');do_layout_propose(self.p,self.claim,sh,provider)
  self.assertEqual(self.calls,[SOL,SOL]);self.assertEqual(self.p.stage(self.job,'layout')['state'],'done');self.assertEqual(len(dependency(self.p,self.job,'layout')['chunks']),2)
 def test_page_correction_retains_paid_passes(self):
  scope={'format':'ueben-layout-scope-1','source_sha256':self.sha,'render_permission_confirmed':True,'title':self.m['title'],'composer':self.m['composer'],'bpm':self.m['bpm'],'lanes':self.m['lanes'],'ignored_source_lanes':[],'first_bar':1};marks=self.m['marks'];ev=self.p.put_artifact(encoded({'format':'ueben-layout-input-evidence-1','source_sha':self.sha,'scope_sha':digest(scope),'marks_sha':digest(marks),'method':'verified-existing-source-or-independent-visual-review'}));sh=self.p.put_artifact(encoded({'format':'ueben-layout-input-1','scope':scope,'marks':marks,'scope_evidence_sha':ev}))
  values={'systems':[{'bbox':[500,1000,4900,8000],'bars':[{'beats':4,'beat_type':4,'quarters_numerator':4,'quarters_denominator':1,'printed_bar':1}]},{'bbox':[4500,1000,9500,8000],'bars':[{'beats':4,'beat_type':4,'quarters_numerator':4,'quarters_denominator':1,'printed_bar':2}]}],'issues':['requires visual review']}
  def mock(path,body):
   if path=='/input_tokens':return {'input_tokens':1000}
   self.calls.append(body['model']);return response(values)
  provider=OpenAIProvider(allow_remote=True,budget_usd=1,max_calls=10,max_output_tokens=1024,request=mock);provider.bind_pipeline(self.p,self.claim);provider.start_journal(self.root/'layout-journal');issue=do_layout_propose(self.p,self.claim,sh,provider)
  self.assertEqual(self.p.stage(self.job,'layout')['state'],'held');row=self.p.pending_reviews()[0];evidence=json.loads(self.p.artifact(row['evidence_sha']).read_text());crop=next(h for h in evidence['artifacts'] if self.p.artifact(h).read_bytes().startswith(b'\x89PNG'))
  a=self.p.put_artifact(encoded({'format':'ueben-layout-page-correction-1','source_sha':self.sha,'scope_sha':sh,'page':1,'crop_sha':crop,'geometry':values['systems'],'method':'independent-visual-source-review'}));c=self.p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));self.p.resolve(issue,c);self.claim=self.p.claim(stages=['layout'])
  do_layout(self.p,self.claim,None,None);self.assertEqual(self.calls,[SOL,SOL]);self.assertEqual(self.p.stage(self.job,'layout')['state'],'done')
 def test_fresh_staff_geometry_on_demand(self):
  self.assertIsNone(do_transcribe(self.p,self.claim,self.provider('journal')))
  self.assertEqual(self.calls.count((SOL,'geometry',list('SATB'))),2)
  self.assertEqual([x for x in self.calls if x[0]==ASTRA],[(ASTRA,[1],['S'])]*2)
 def test_unresolved_region_holds_and_no_duplicate_spend_on_review(self):
  issue=do_transcribe(self.p,self.claim,self.provider('journal',fail_local=True));self.assertIsNotNone(issue);self.assertEqual(self.p.stage(self.job,'transcribe')['state'],'held');self.assertEqual(len(self.calls),6)
  evidence=json.loads(self.p.artifact(self.p.pending_reviews()[0]['evidence_sha']).read_text());reports=[]
  for h in evidence['artifacts']:
   raw=self.p.artifact(h).read_bytes()
   if raw.startswith(b'{'):
    obj=json.loads(raw)
    if obj.get('format')=='ueben-notation-gap-scan-1':reports.append(obj)
  self.assertEqual(len(reports),2);self.assertEqual(sorted(len(r['gaps']) for r in reports),[0,1]);self.assertEqual(next(r for r in reports if r['gaps'])['gaps'][0]['lane'],'S')
  row=self.p.pending_reviews()[0];layout=dependency(self.p,self.job,'layout');ch=layout['chunks'][0];spec=ch['spec'];draft=norm(spec,{'bars':[{'bar':1,'lanes':[{'lane':l,'events':[{'p':[{'S':'C5','A':'E4','T':'G4','B':'C3'}[l]],'n':4,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False}]} for l in spec['lanes']]}],'issues':[]});a=self.p.put_artifact(encoded({'format':'ueben-notation-correction-1','source_sha':self.sha,'crop_sha':ch['crop_sha'],'draft':draft,'method':'independent-visual-source-review'}));c=self.p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));self.p.resolve(issue,c);self.claim=self.p.claim(stages=['transcribe']);self.assertIsNone(do_transcribe(self.p,self.claim,self.provider('journal2',fail_local=True)));self.assertEqual(len(self.calls),6)
 def test_polyphony_scope_keeps_existing_passes_and_separate_rhythms(self):
  from pipeline_notation import polyphony_layout,validate_polyphony_plan
  import copy
  issue=do_transcribe(self.p,self.claim,self.provider('journal',disagree=False,polyphonic=True))
  self.assertIsNotNone(issue);self.assertEqual(len(self.calls),2) # no wasted monophonic Astra
  base=dependency(self.p,self.job,'layout');row=self.p.pending_reviews()[0]
  evidence=json.loads(self.p.artifact(row['evidence_sha']).read_text());self.assertIn(self.sha,evidence['artifacts'])
  request=next(json.loads(self.p.artifact(h).read_text()) for h in evidence['artifacts'] if self.p.artifact(h).read_bytes().startswith(b'{') and json.loads(self.p.artifact(h).read_text()).get('format')=='ueben-independent-voice-scope-request-1');self.assertEqual(request['all_system_crop_shas'],[c['crop_sha'] for c in base['chunks']]);self.assertEqual(request['affected_cells'][0]['lane'],'B')
  plan={'format':'ueben-polyphony-scope-1','source_sha':self.sha,'crop_sha':base['chunks'][0]['crop_sha'],'method':'independent-visual-source-review','lanes':[{'parent':'B','lane':'Bsolo','part':'B1','label':'Bass solo','role':'upper-solo-lower-chorus','bars':[1]}]}
  bad=copy.deepcopy(plan);bad['lanes'][0]['part']='B'
  with self.assertRaises(ValueError):validate_polyphony_plan(base,bad)
  a=self.p.put_artifact(encoded(plan));c=self.p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));self.p.resolve(issue,c);self.claim=self.p.claim(stages=['transcribe'])
  self.assertIsNone(do_transcribe(self.p,self.claim,self.provider('journal2',disagree=False,polyphonic=True)))
  self.assertEqual(self.calls,[(SOL,[1],list('SATB'))]*2+[(SOL,[1],['B','Bsolo'])]*2+[(SOL,[2],list('SATB'))]*2)
  d=dependency(self.p,self.job,'transcribe');layout=polyphony_layout(self.p,self.job)
  self.assertEqual(dependency(self.p,self.job,'layout'),base)
  self.assertEqual(d['layout_sha'],digest(layout));self.assertFalse(d['score_verified'])
  first=d['chunks'][0]['agreed']['bars'][0]['lanes'];self.assertEqual([e['n'] for e in first[-2]['events']],[4]);self.assertEqual([e['n'] for e in first[-1]['events']],[1,3]);self.assertEqual(first[-1]['events'][0]['p'],[])
  self.assertEqual(d['chunks'][1]['agreed']['bars'][0]['lanes'][-1]['events'][0]['p'],[])
  reference=self.p.put_artifact(encoded({'format':'ueben-independent-notation-reference-1','source_sha':self.sha,'layout_sha':digest(layout),'method':'independent-visual-source-review','readings':[{'spec':x['spec'],'draft':x['agreed']} for x in d['chunks']]}));self.assertIsNone(do_verify(self.p,self.p.claim(stages=['verify']),reference))
  from pipeline_compile import prepare_canonical
  canonical=prepare_canonical(self.p,self.p.claim(stages=['compile']));parsed=json.loads(self.p.artifact(canonical['parsed_sha']).read_text());self.assertEqual(len(parsed['parts']),5)
 def test_future_polyphonic_system_reads_expanded_scope_on_first_pass(self):
  from pipeline_notation import polyphony_layout
  issue=do_transcribe(self.p,self.claim,self.provider('journal',disagree=False,polyphonic=True))
  base=dependency(self.p,self.job,'layout');row=self.p.pending_reviews()[0]
  plan={'format':'ueben-polyphony-scope-1','source_sha':self.sha,'crop_sha':base['chunks'][0]['crop_sha'],'method':'independent-visual-source-review','lanes':[{'parent':'B','lane':'Bsolo','part':'B1','label':'Bass solo','role':'upper-solo-lower-chorus','bars':[1,2]}]}
  a=self.p.put_artifact(encoded(plan));c=self.p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));self.p.resolve(issue,c);self.claim=self.p.claim(stages=['transcribe'])
  self.assertIsNone(do_transcribe(self.p,self.claim,self.provider('journal2',disagree=False,polyphonic=True)))
  self.assertEqual(self.calls,[(SOL,[1],list('SATB'))]*2+[(SOL,[1],['B','Bsolo'])]*2+[(SOL,[2],['S','A','T','B','Bsolo'])]*2)
  d=dependency(self.p,self.job,'transcribe');self.assertEqual(d['layout_sha'],digest(polyphony_layout(self.p,self.job)))
  self.assertEqual([e['n'] for e in d['chunks'][1]['agreed']['bars'][0]['lanes'][-1]['events']],[1,3])
 def test_application_budget_stops_before_generation_and_retains_paid_pass(self):
  self.p.set_budget(datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m'),12300,12300)
  issue=do_transcribe(self.p,self.claim,self.provider('journal',disagree=False))
  self.assertIsNotNone(issue);self.assertEqual(self.p.stage(self.job,'transcribe')['state'],'held');self.assertEqual(len(self.calls),1)
  row=self.p.pending_reviews()[0];evidence=json.loads(self.p.artifact(row['evidence_sha']).read_text())
  self.assertIn('budget reached before generation',evidence['reason'])
  counts=self.p.db.execute('SELECT COUNT(*),SUM(actual_micros),SUM(actual_micros IS NULL) FROM api_reservation').fetchone()
  self.assertEqual(tuple(counts),(1,4000,0))
  self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM notation_passes').fetchone()[0],1)
 def test_budget_review_batch_completes_exact_suffix_without_more_api(self):
  self.p.set_budget(datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m'),12300,12300)
  issue=do_transcribe(self.p,self.claim,self.provider('journal',disagree=False));self.assertIsNotNone(issue)
  row=self.p.pending_reviews()[0];evidence=json.loads(self.p.artifact(row['evidence_sha']).read_text());layout=dependency(self.p,self.job,'layout')
  scopes=[(x,json.loads(self.p.artifact(x).read_text())) for x in evidence['artifacts'] if self.p.artifact(x).read_bytes().startswith(b'{')]
  scope_sha,scope=next((x,v) for x,v in scopes if v.get('format')=='ueben-notation-budget-review-1')
  self.assertEqual(scope['reviewable_crop_shas'],[c['crop_sha'] for c in layout['chunks']])
  self.assertIn(self.sha,evidence['artifacts'])
  readings=[]
  for ch in layout['chunks']:
   spec=ch['spec'];draft=norm(spec,{'bars':[{'bar':b['bar'],'lanes':[{'lane':l,'events':[{'p':[{'S':'C5','A':'E4','T':'G4','B':'C3'}[l]],'n':4,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False}]} for l in spec['lanes']]} for b in spec['bars']],'issues':[]})
   readings.append({'crop_sha':ch['crop_sha'],'draft':draft})
  item={'format':'ueben-notation-corrections-1','source_sha':self.sha,'layout_sha':digest(layout),'scope_sha':scope_sha,'method':'independent-visual-source-review','readings':readings}
  a=self.p.put_artifact(encoded(item));c=self.p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));self.p.resolve(issue,c)
  self.claim=self.p.claim(stages=['transcribe']);self.assertIsNone(do_transcribe(self.p,self.claim,None));self.assertEqual(len(self.calls),1)
  self.assertEqual(len(dependency(self.p,self.job,'transcribe')['chunks']),2)
  self.assertEqual(self.p.db.execute('SELECT COUNT(*) FROM api_reservation').fetchone()[0],1)
 def test_boundary_review_can_correct_exact_prior_review_without_losing_history(self):
  from unittest.mock import patch
  from pipeline_notation import boundary_conflicts
  p=self.p;j=self.job;layout=dependency(p,j,'layout')
  drafts=[]
  for ch in layout['chunks']:
   spec=ch['spec'];draft=norm(spec,{'bars':[{'bar':b['bar'],'lanes':[{'lane':l,'events':[{'p':[{'S':'C5','A':'E4','T':'G4','B':'C3'}[l]],'n':4,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False}]} for l in spec['lanes']]} for b in spec['bars']],'issues':[]})
   drafts.append(draft)
  # Hold from an original independently reviewed correction with wrong tie.
  from pipeline_notation import hold
  issue=hold(p,self.claim,'Unresolved localized notation; inspect exact source crop and independent readings',[layout['chunks'][0]['crop_sha']])
  row=p.pending_reviews()[0];bad=json.loads(json.dumps(drafts[0]));bad['bars'][-1]['lanes'][0]['events'][-1]['ts']=['C5']
  item={'format':'ueben-notation-correction-1','source_sha':self.sha,'crop_sha':layout['chunks'][0]['crop_sha'],'draft':bad,'method':'independent-visual-source-review'}
  a=p.put_artifact(encoded(item));prior=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(issue,prior)
  claim=p.claim(stages=['transcribe'])
  with patch('pipeline_notation.localized_chunk',return_value=(drafts[1],[])):issue=do_transcribe(p,claim,None)
  row=p.pending_reviews()[0];ev=json.loads(p.artifact(row['evidence_sha']).read_text())
  scope_sha,scope=next((x,json.loads(p.artifact(x).read_text())) for x in ev['artifacts'] if p.artifact(x).read_bytes().startswith(b'{') and json.loads(p.artifact(x).read_text()).get('format')=='ueben-notation-boundary-review-1')
  self.assertEqual(scope['conflicts'][0]['lane'],'S')
  item={'format':'ueben-notation-boundary-corrections-1','source_sha':self.sha,'layout_sha':digest(layout),'scope_sha':scope_sha,'method':'independent-visual-source-review','readings':[{'crop_sha':ch['crop_sha'],'draft':draft,'supersedes':prior if idx==0 else None} for idx,(ch,draft) in enumerate(zip(layout['chunks'],drafts))]}
  a=p.put_artifact(encoded(item));c=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(issue,c)
  claim=p.claim(stages=['transcribe'])
  with patch('pipeline_notation.localized_chunk',side_effect=AssertionError('No new read needed')):self.assertIsNone(do_transcribe(p,claim,None))
  self.assertEqual(p.db.execute('SELECT old_sha FROM notation_correction_history').fetchone()[0],prior)
 def test_monotonic_scope_extension_retains_earlier_expanded_correction(self):
  from pipeline_notation import hold,polyphony_layout,reviewed_rest
  p=self.p;j=self.job;layout=dependency(p,j,'layout')
  first,second=layout['chunks']
  prior={'format':'ueben-polyphony-scope-1','source_sha':self.sha,'crop_sha':first['crop_sha'],'method':'independent-visual-source-review','lanes':[{'parent':'B','lane':'Bsolo','part':'B1','label':'Bass solo','role':'upper-solo-lower-chorus','bars':[1]}]}
  prior_sha=p.put_artifact(encoded(prior))
  polyphony_layout(p,j);p.db.execute("INSERT INTO notation_polyphony VALUES(?,?,?)",(j,prior_sha,'e'*64))
  expanded=polyphony_layout(p,j);spec=expanded['chunks'][0]['spec']
  def draft(spec):
   return norm(spec,{'bars':[{'bar':b['bar'],'lanes':[{'lane':l,'events':[{'p':[{'S':'C5','A':'E4','T':'G4','B':'C3','Bsolo':'G3','Asub':'C4'}[l]],'n':4,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False}]} for l in spec['lanes']]} for b in spec['bars']],'issues':[]})
  issue=hold(p,self.claim,'Unresolved localized notation; inspect exact source crop and independent readings',[first['crop_sha']]);row=p.pending_reviews()[0]
  item={'format':'ueben-notation-correction-1','source_sha':self.sha,'crop_sha':first['crop_sha'],'draft':draft(spec),'method':'independent-visual-source-review'}
  a=p.put_artifact(encoded(item));c=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(issue,c)
  claim=p.claim(stages=['transcribe'])
  from unittest.mock import patch
  with patch('pipeline_notation.localized_chunk',return_value=(None,[])):issue=do_transcribe(p,claim,None)
  row=p.pending_reviews()[0];spec2={**expanded['chunks'][1]['spec'],'lanes':[*expanded['chunks'][1]['spec']['lanes'],'Asub']}
  d=draft(spec2);d['bars'][0]['lanes'][-2]['events']=reviewed_rest(spec2['bars'][0])
  plan={**prior,'format':'ueben-polyphony-scope-2','crop_sha':second['crop_sha'],'previous_scope_sha':prior_sha,'lanes':[*prior['lanes'],{'parent':'A','lane':'Asub','part':'A2','label':'Alto lower','role':'lower-divisi-upper-main','bars':[2]}],'draft':norm(spec2,d)}
  a=p.put_artifact(encoded(plan));c2=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],'artifact_sha':a}));p.resolve(issue,c2)
  claim=p.claim(stages=['transcribe'])
  with patch('pipeline_notation.localized_chunk',side_effect=AssertionError('No new read needed')):self.assertIsNone(do_transcribe(p,claim,None))
  d=dependency(p,j,'transcribe');self.assertEqual(d['chunks'][0]['agreed']['bars'][0]['lanes'][-1]['events'][0]['p'],[])
  self.assertEqual(d['chunks'][0]['correction_sha'],c)
  self.assertEqual(d['chunks'][1]['agreed']['bars'][0]['lanes'][-1]['events'][0]['p'],['C4'])
if __name__=='__main__':unittest.main()
