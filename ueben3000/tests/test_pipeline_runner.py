import json,unittest
from unittest.mock import patch
from pipeline import digest
from pipeline_intake import encoded
from pipeline_notation import dependency,do_reuse_verified
from pipeline_runner import Runner,set_stage_inputs
from gpt_real_benchmark import norm
import test_pipeline_notation as fixture

class RunnerTests(unittest.TestCase):
 def setUp(self):
  self.f=fixture.NotationPipeline('test_localizes_only_disagreement_and_keeps_draft_unverified');self.f.setUp();self.p=self.f.p
 def tearDown(self):self.f.tearDown()
 def test_reuse_verified_exact_existing_without_provider(self):
  p=self.p;l=dependency(p,self.f.job,'layout');readings=[]
  for c in l['chunks']:
   spec=c['spec'];d={'bars':[{'bar':b['bar'],'lanes':[{'lane':lane,'events':[{'p':[{'S':'C5','A':'E4','T':'G4','B':'C3'}[lane]],'n':4,'d':1,'l':'la','sy':'single','ts':[],'te':[],'u':False}]} for lane in spec['lanes']]} for b in spec['bars']],'issues':[]};readings.append({'spec':spec,'draft':norm(spec,d)})
  shared={'source_sha':l['source_sha'],'layout_sha':digest(l)}
  t=p.put_artifact(encoded({'format':'ueben-existing-notation-1',**shared,'readings':readings}));r=p.put_artifact(encoded({'format':'ueben-independent-notation-reference-1',**shared,'method':'verified-exact-edition','readings':readings}));a=p.put_artifact(encoded({'format':'ueben-existing-score-acceptance-1',**shared,'transcription_sha':t,'reference_sha':r,'method':'previous-independent-source-verification','result':'verified'}));h=p.put_artifact(encoded({'format':'ueben-existing-verified-transcription-1',**shared,'method':'authorized-exact-edition-reuse','transcription_sha':t,'reference_sha':r,'prior_acceptance_sha':a}))
  do_reuse_verified(p,self.f.claim,h);self.assertEqual(dependency(p,self.f.job,'transcribe')['new_api_calls'],0)
  x=Runner(p,self.f.root,provider_factory=lambda *_:self.fail('No provider needed')).run_one(['verify']);self.assertEqual(x['state'],'done');self.assertEqual(p.db.execute('SELECT COUNT(*) FROM api_reservation').fetchone()[0],0)
 def test_input_hash_is_fixed_before_stage_claim(self):
  p=self.p;j=self.f.job;before=p.stage(j,'compile');h=p.put_artifact(b'fixture input');set_stage_inputs(p,j,'compile',{'pron_sha':h})
  with self.assertRaisesRegex(ValueError,'already fixed'):set_stage_inputs(p,j,'compile',{'pron_sha':p.put_artifact(b'different fixture')})
  self.assertEqual(p.db.execute("SELECT COUNT(*) FROM adapter_inputs").fetchone()[0],1)
if __name__=='__main__':unittest.main()
