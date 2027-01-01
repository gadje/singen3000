"""Full private controller + actual Worker/R2/HTTP/Chromium fixture acceptance."""
import contextlib,hashlib,hmac,json,subprocess,unittest,os,time
from pathlib import Path
from unittest.mock import patch
from preview_client import PreviewClient,stage_player,materialize
from preview_browser import probe
from member_browser import probe_member
from pipeline_native import do_render,do_audio_qa,do_package
from pipeline_notation import dependency
from pipeline_publish import Publisher,LiveReader
from pipeline_runner import Runner,set_stage_inputs
from pipeline_intake import encoded
from source_register_client import SourceRegistrar
from publish_revision import RevisionPublisher
import test_pipeline_native as f

ROOT=Path(__file__).resolve().parents[1]
@contextlib.contextmanager
def serve(script):
 server=subprocess.Popen(['node',str(ROOT/'site-integration/tests'/script)],stdin=subprocess.PIPE,stdout=subprocess.PIPE,text=True,stderr=subprocess.DEVNULL)
 try:
  info=json.loads(server.stdout.readline());yield info
 finally:
  server.stdin.close()
  try:server.wait(timeout=4)
  except subprocess.TimeoutExpired:server.terminate();server.wait(timeout=4)
  server.stdout.close()

class PreviewTests(unittest.TestCase):
 def setUp(self):
  self.fx=f.Native('test_adopt_exact_native_after_lease_loss_and_package');self.fx.variable_timing=self._testMethodName=='test_source_to_preview_and_publication_actual_browser';self.fx.setUp()
  self.p=p=self.fx.p;self.j=self.fx.job
  with patch('runtime.native_integrity.verify',return_value={'test-only':'0'*64}):do_render(p,p.claim(stages=['render']),self.fx.root)
  do_audio_qa(p,p.claim(stages=['audio_qa']),self.fx.root);do_package(p,p.claim(stages=['package']),self.fx.root)
 def tearDown(self):self.fx.tearDown()
 def test_preview_transport_no_pointer_and_exact_readback(self):
  with serve('preview-server.mjs') as info:
   client=PreviewClient(info['url'],info['write'],info['read'],local=True);dest=self.fx.f.f.root/'candidate';materialize(self.p,self.j,dest)
   self.assertEqual(client.upload(dest)['state'],'ready');self.assertEqual(client.upload(dest)['state'],'ready');self.assertTrue(client.verify(dest)['access_isolated'])
   # A transport check is intentionally not a browser acceptance receipt.
   self.assertEqual(self.p.stage(self.j,'stage_player')['state'],'pending')
 def test_private_only_candidate_transport_and_publication_denial(self):
  with serve('preview-server.mjs') as info:
   client=PreviewClient(info['url'],info['write'],info['read'],local=True);dest=self.fx.f.f.root/'candidate';materialize(self.p,self.j,dest)
   # Original synthetic fixture; verify private-only receipt handling.
   path=dest/'receipt.json';r=json.loads(path.read_text());r.update(distribution_permission_confirmed=False,private_preview_only=True);path.write_text(json.dumps(r))
   from publish_split import checked,submit
   with self.assertRaises(ValueError):checked(dest)
   with self.assertRaises(ValueError):submit(dest,'https://example.invalid','1'*64,'2'*64)
   self.assertEqual(client.upload(dest)['state'],'ready');self.assertTrue(client.verify(dest)['access_isolated'])
 @unittest.skipUnless(os.environ.get('UEBEN_BROWSER_TEST')=='1','Browser acceptance runs in dedicated Chromium CI')
 def test_source_to_preview_and_publication_actual_browser(self):
  with serve('preview-server.mjs') as info,serve('publication-server.mjs') as prod:
   client=PreviewClient(info['url'],info['write'],info['read'],local=True)
   # Simulate the worker dying after exact upload/readback but before
   # the independent browser result. Reconciliation must adopt the same
   # ready package rather than create a different candidate.
   def interrupted(*args):raise RuntimeError('Test-only lost browser result')
   run=Runner(self.p,self.fx.root,preview_client=client,playback_probe=interrupted)
   self.assertEqual(run.run_one(['stage_player'])['state'],'reconcile')
   run.playback_probe=lambda client,r,d:probe(client,r,d,chromium=os.environ.get('UEBEN_CHROMIUM_PATH'))
   result=run.reconcile_publication(self.j,'stage_player')
   self.assertTrue(result);stage=dependency(self.p,self.j,'stage_player');self.assertEqual(stage['readback']['source'],self.fx.f.f.sha);self.assertEqual(len(stage['readback']['audio']),4)
   self.assertEqual(self.p.stage(self.j,'publish')['state'],'pending')
   def ticket():
    expiry=str(int(time.time()*1000)+600000);return expiry+'.'+hmac.new(prod['listen'].encode(),('listen:'+expiry).encode(),hashlib.sha256).hexdigest()
   registrar=SourceRegistrar(prod['url'],prod['source'],local_test=True)
   reader=LiveReader(prod['url'],ticket,local=True);revision=RevisionPublisher(prod['url'],prod['revision'],local=True)
   with self.assertRaisesRegex(ValueError,'not explicitly enabled'):Publisher(prod['url'],prod['publish'],registrar,reader,local=True)
   publisher=Publisher(prod['url'],prod['publish'],registrar,reader,revision_client=revision,enabled=True,local=True)
   options={'format':'ueben-publication-target-1','source':stage['readback']['source'],'package':stage['readback']['package'],'destination':prod['url'],'previous':None,'filename':'original-technical-test.pdf'}
   set_stage_inputs(self.p,self.j,'publish',{'target_sha':self.p.put_artifact(encoded(options))})
   run.publisher=publisher
   # The actual publication commits, then the adapter loses its response.
   # The next invocation must query and adopt that exact receipt.
   from pipeline_publish import submit as real_submit
   def interrupted_submit(*args,**kw):
    real_submit(*args,**kw);raise RuntimeError('Test-only lost publication receipt')
   with patch('pipeline_publish.submit',side_effect=interrupted_submit):self.assertEqual(run.run_one(['publish'])['state'],'reconcile')
   run.reconcile_publication(self.j,'publish')
   self.assertEqual(run.run_one(['live_verify'])['state'],'done')
   final=dependency(self.p,self.j,'live_verify');self.assertTrue(final['readback']['private_access']);self.assertEqual(final['readback']['package'],stage['readback']['package'])
   probe_member(prod['url'],stage['readback']['source'],prod['password'],4,chromium=os.environ.get('UEBEN_CHROMIUM_PATH'))
if __name__=='__main__':unittest.main()
