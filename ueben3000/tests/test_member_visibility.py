"""Synthetic original receipt-chain fixtures, no real score or external effects."""
import tempfile,unittest,json
from pathlib import Path
from pipeline import Pipeline,DAG,GATES,digest
from pipeline_intake import encoded,attach_rights
from member_visibility import build_proof,CONTROLS
class VisibilityProof(unittest.TestCase):
 def setUp(self):
  self.tmp=tempfile.TemporaryDirectory();self.p=Pipeline(Path(self.tmp.name));self.source='a'*64;self.job=self.p.register(self.source,'b'*64)[0];self.origin='https://member.example.invalid';self.staging='https://preview.example.invalid';self.audio=[{'part':0,'bytes':100,'sha256':'c'*64}]
 def tearDown(self):self.p.close();self.tmp.cleanup()
 def fill(self,distribution=True,stop_before_live=False,wrong_readback=False,manifest_bytes=None,stop_before_publish=False):
  p=self.p;j=self.job;source=self.source
  def artifact(d):return p.put_artifact(encoded(d))
  def complete(stage,d):
   c=p.claim(stages=[stage]);self.assertEqual(c['job'],j);h=artifact(d);p.complete(j,stage,c['token'],{'job':j,'stage':stage,'input_sha':c['input_sha'],'artifact_sha':h,'checks':{k:True for k in GATES[stage]}});return h
  complete('source',{'fixture':'source'})
  evidence=artifact({'format':'ueben-permission-evidence-1','source_sha':source,'private_render_permission':True,'allow_remote_transcription':False,'distribution_permission':distribution})
  rights={'format':'ueben-rights-1','source_sha':source,'private_render_permission':True,'allow_remote_transcription':False,'distribution_permission':distribution,'permission_evidence_sha':evidence}
  self.rights=complete('rights',rights);attach_rights(p,j,self.rights)
  for stage in ('layout','transcribe','verify','compile','display','render','audio_qa'):complete(stage,{'fixture':stage})
  manifest={'format':'UEBEN-SPLIT-1','metadata':{'sha256':source},'audio':self.audio} if manifest_bytes is None else json.loads(manifest_bytes);self.audio=manifest['audio'];self.package=artifact(manifest) if manifest_bytes is None else p.put_artifact(manifest_bytes);pkg={'format':'ueben-pipeline-package-1','source_sha':source,'assets':{'manifest.json':self.package}};complete('package',pkg)
  readback={'format':'ueben-preview-readback-1','origin':self.staging,'source':source,'package':self.package,'audio':self.audio,'access_isolated':True}
  ctrl={'format':'ueben-preview-controls-1','origin':self.staging,'source':source,'package':self.package,'controls':{k:True for k in CONTROLS}}
  self.preview=complete('stage_player',{'format':'ueben-pipeline-stage-player-1','package_sha':digest(pkg),'readback':readback,'controls':ctrl})
  if stop_before_publish:return
  intent=artifact({'format':'ueben-publication-intent-1','source':source,'package':self.package,'origin':self.origin,'previous':None,'revision':'d'*64,'filename':'original technical fixture.pdf'})
  pub={'format':'ueben-pipeline-publication-1','intent_sha':intent,'package_sha':digest(pkg),'receipt':{'ok':True,'state':'Published','sha256':source,'payload_sha256':self.package}};self.pub=complete('publish',pub)
  if not stop_before_live:
   self.live=complete('live_verify',{'format':'ueben-pipeline-live-verify-1','publication_sha':digest(pub),'readback':{'format':'ueben-live-readback-1','origin':self.origin,'source':source,'package':('e'*64 if wrong_readback else self.package),'audio':self.audio,'private_access':True}})
 def test_exact_receipt_chain_and_expected_member_cas(self):
  self.fill();p=build_proof(self.p,self.job,self.origin,'f'*64);self.assertEqual(p['source'],self.source);self.assertEqual(p['package'],self.package);self.assertEqual(p['rights_sha'],self.rights);self.assertEqual(p['stage_player_sha'],self.preview);self.assertEqual(p['publication_sha'],self.pub);self.assertEqual(p['readback_sha'],self.live);self.assertEqual(p['previous_proof'],'f'*64)
  with self.assertRaises(ValueError):build_proof(self.p,self.job,'https://foreign.example.invalid',None)
 def test_private_preview_only_does_not_grant_member_access(self):
  self.fill(distribution=False)
  with self.assertRaises(ValueError):build_proof(self.p,self.job,self.origin,None)
 def test_missing_live_verification_fails_closed(self):
  self.fill(stop_before_live=True)
  with self.assertRaises(ValueError):build_proof(self.p,self.job,self.origin,None)
 def test_mismatched_live_package_fails_closed(self):
  self.fill(wrong_readback=True)
  with self.assertRaises(ValueError):build_proof(self.p,self.job,self.origin,None)
if __name__=='__main__':unittest.main()
