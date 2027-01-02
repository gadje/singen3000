"""Synthetic receipts and transport doubles; no real user content or effects."""
import json,unittest,os,tempfile
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import patch,Mock
from production_controller import run,authorize,prepare_targets,publication_tick,install_budget,provider_factory,prepare_budget_policy
from pipeline import digest
from pipeline_runner import get_inputs
from test_member_visibility import VisibilityProof
from test_hosted_services import HostedServices
from test_history_bootstrap import CONFIG
from test_member_visibility_client import FixtureClient,FixtureReader
from test_cutover_guard import Guard
from pipeline_compile import native_profile
from drive_intake import config,fingerprint
from cutover_guard import GATES

class Controller(unittest.TestCase):
 def test_placeholder_or_missing_approval_cannot_activate(self):
  f=HostedServices();f.setUp();g=Guard();p={**f.p,'profile_sha':digest(native_profile()),'drive_config_sha':fingerprint(config(CONFIG))};r,h=g.receipts(p,[x for x in GATES if x!='owner_cutover_approval'],kind='verified')
  with patch.dict(os.environ,{'UEBEN_PUBLISH_ORIGIN':f.v['backend_origin']}):
   with self.assertRaises(ValueError):authorize(p,r,h,json.dumps(f.v),CONFIG,locked_plan_sha=digest(p),locked_deployment_sha=f.v['deployment_sha'])
   r,h=g.receipts(p,kind='verified');scope=authorize(p,r,h,json.dumps(f.v),CONFIG,locked_plan_sha=digest(p),locked_deployment_sha=f.v['deployment_sha']);self.assertEqual(scope.backend,f.v['backend_origin'])
   q={**p,'profile_sha':'1'*64};r,h=g.receipts(q,kind='verified')
   with self.assertRaises(ValueError):authorize(q,r,h,json.dumps(f.v),CONFIG,locked_plan_sha=digest(q),locked_deployment_sha=f.v['deployment_sha'])
 def test_private_only_candidate_does_not_read_member_or_configure_target(self):
  f=VisibilityProof();f.setUp();self.addCleanup(f.tearDown);f.fill(distribution=False,stop_before_publish=True);client=Mock()
  ready,v=prepare_targets(f.p,None,SimpleNamespace(backend=f.origin),client);self.assertEqual(ready,[]);self.assertEqual(v,{'private_only':1});client.status.assert_not_called();self.assertEqual(get_inputs(f.p,f.job,'publish'),{})
 def test_scoped_exact_target_saved_once_no_transfer(self):
  f=VisibilityProof();f.setUp();self.addCleanup(f.tearDown);f.fill(stop_before_publish=True);client=Mock();client.status.return_value={'package':'f'*64,'enabled':True};scope=SimpleNamespace(backend=f.origin)
  with patch('production_controller.exact_filename',return_value='technical-original.pdf') as name:
   ready,v=prepare_targets(f.p,None,scope,client);self.assertEqual(ready,[f.job]);self.assertEqual(v,{})
   old=get_inputs(f.p,f.job,'publish')['target_sha'];t=json.loads(f.p.artifact(old).read_text());self.assertEqual(t,{'format':'ueben-publication-target-1','source':f.source,'package':f.package,'destination':f.origin,'previous':'f'*64,'filename':'technical-original.pdf'})
   self.assertEqual(prepare_targets(f.p,None,scope,client)[0],[f.job]);name.assert_called_once();client.status.assert_called_once()
 def test_transient_target_issue_skips_new_publish_not_other_readback(self):
  f=VisibilityProof();f.setUp();self.addCleanup(f.tearDown);f.fill(stop_before_publish=True);client=Mock();client.status.side_effect=RuntimeError('sensitive error');runner=Mock();runner.run_one.return_value=None
  v=publication_tick(f.p,runner,None,SimpleNamespace(backend=f.origin),client,Mock());self.assertEqual(v,{'target_held':1});self.assertEqual(runner.run_one.call_args_list[0].kwargs['job_ids'],[]);self.assertEqual(runner.run_one.call_args_list[1].args,({'live_verify'},))
  self.assertNotIn('sensitive',str(v));self.assertEqual(f.p.stage(f.job,'publish')['state'],'pending')
 def test_actual_job_selector_and_budget_default_no_effect(self):
  f=VisibilityProof();f.setUp();self.addCleanup(f.tearDown);other=f.p.register('c'*64,'b'*64)[0];self.assertIsNone(f.p.claim(stages=['source'],job_ids=[]));self.assertEqual(f.p.claim(stages=['source'],scheduled=True,job_ids=[other])['job'],other)
  with patch('production_controller.snapshot_external') as snapshot,patch('production_controller.OpenAIProvider') as provider:
   self.assertIsNone(install_budget(f.p,f.p.root,{'allow_paid':False},prior_scope_sha=None,locked_prior_cost_sha=None));snapshot.assert_not_called();self.assertIsNone(provider_factory({'allow_paid':False})(f.p,{}));provider.assert_not_called()
   with self.assertRaises(ValueError):install_budget(f.p,f.p.root,{'allow_paid':True},prior_scope_sha=None,locked_prior_cost_sha=None)
 def test_invalid_prior_debit_holds_paid_only_and_keeps_plan_unmodified(self):
  p={'allow_paid':True,'monthly_micros':5000000,'per_source_micros':2000000,'allow_publish':True}
  with patch('production_controller.install_budget',side_effect=ValueError('prior debit changed')),patch('production_controller.OpenAIProvider') as provider:
   month,effective,status=prepare_budget_policy(None,None,p,prior_scope_sha='a'*64,locked_prior_cost_sha='b'*64)
   self.assertIsNone(month);self.assertEqual(status,'held');self.assertFalse(effective['allow_paid']);self.assertTrue(effective['allow_publish']);self.assertTrue(p['allow_paid'])
   self.assertIsNone(provider_factory(effective)(None,{}));provider.assert_not_called()
 def test_full_controller_constructs_distinct_private_preview_and_live_clients(self):
  # A real top-level constructor path with technical scope only; all transport
  # and source acquisition are replaced by no-effect mocks.
  from stage_services import ORIGIN
  f=HostedServices();f.setUp();g=Guard();p={**f.p,'profile_sha':digest(native_profile()),'drive_config_sha':fingerprint(config(CONFIG))};r,h=g.receipts(p,kind='verified')
  stage={'origin':ORIGIN,'review_worker':'c'*64,'preview_write':'d'*64,'preview_read':'e'*64,'sites_dispatch':'technical-dispatch','dot_review_public_pem':'fixture'}
  with tempfile.TemporaryDirectory() as td:
   root=Path(td);d=root/'review-worker-private';d.mkdir();key=d/'history-bootstrap-private.pem';key.write_text('-----BEGIN PRIVATE KEY-----\ntechnical fixture only');key.chmod(0o600)
   args=dict(member_raw=json.dumps(f.v),stage_raw='fixture',drive_raw=CONFIG,drive_identity_raw='fixture',locked_plan_sha=digest(p),locked_deployment_sha=f.v['deployment_sha'])
   env={'UEBEN_PUBLISH_ORIGIN':f.v['backend_origin'],'UEBEN_PREVIEW_ORIGIN':ORIGIN}
   with patch.dict(os.environ,env,clear=True),patch('production_controller.parse',return_value=stage),patch('production_controller.DriveIdentity'),patch('production_controller.refresh'),patch('production_controller.run_locked',return_value={'upload_status':'checked','drive_status':'checked'}) as ingress,patch('production_controller.tick',return_value={}) as tick,patch('production_controller.publication_tick',return_value={}) as publish:
    result=run(root,p,r,h,**args);self.assertEqual(result['metadata'],'checked');self.assertEqual(result['budget_status'],'disabled');ingress.assert_called_once();tick.assert_called_once();publish.assert_called_once()
    runner=tick.call_args.args[1];self.assertEqual(runner.preview_client.site,ORIGIN);self.assertEqual(runner.publisher.site,f.v['backend_origin']);self.assertNotEqual(runner.preview_client.site,runner.publisher.site)
 def test_exact_live_verification_resumes_member_slot(self):
  f=VisibilityProof();f.setUp();self.addCleanup(f.tearDown);f.origin='http://127.0.0.1:8899';f.staging='http://127.0.0.1:8898';f.fill();client=FixtureClient(f.origin);reader=FixtureReader(f.origin);runner=Mock();runner.run_one.return_value=None
  v=publication_tick(f.p,runner,None,SimpleNamespace(backend=f.origin),client,reader);self.assertEqual(v,{'member_verified':1});self.assertEqual(client.approvals,1);self.assertEqual(publication_tick(f.p,runner,None,SimpleNamespace(backend=f.origin),client,reader),{});self.assertEqual(client.approvals,1)
if __name__=='__main__':unittest.main()
