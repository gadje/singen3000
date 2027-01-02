"""Synthetic activation fixtures, no real production effects or credentials."""
import datetime,json,tempfile,unittest,os
from pathlib import Path
from unittest.mock import patch
from pipeline import Pipeline,digest
from fly_production_boot import parse_activation,boot
from fly_budget_audit import audit
from test_cutover_guard import Guard
from cutover_guard import GATES

class Boot(unittest.TestCase):
 def manifest(self,*,mode='production_candidate',paid=False,missing=None):
  g=Guard();p=g.plan(mode);p['allow_publish']=True;p['publish_origin']=p['backend_origin'];p.update(allow_paid=paid,monthly_micros=5_000_000 if paid else 0,per_source_micros=2_000_000 if paid else 0)
  r,h=g.receipts(p,[x for x in GATES if x!=missing],kind='verified' if mode=='production_candidate' else 'placeholder')
  return {'format':'ueben-production-activation-1','plan':p,'receipts':r,'receipt_locks':h,'plan_sha':digest(p),'deployment_sha':'a'*64,'prior_scope_sha':'b'*64 if paid else None,'prior_cost_sha':'c'*64 if paid else None}
 def test_no_execution_for_absent_manifest_missing_approval_or_simulation(self):
  for a in ('',self.manifest(mode='simulation'),self.manifest(missing='owner_cutover_approval')):
   with patch.dict(os.environ,{},clear=True),patch('fly_production_boot.run') as run,patch('fly_production_boot.os.chown') as chown:
    if a:os.environ.update(UEBEN_PRODUCTION_ACTIVATION=json.dumps(a),UEBEN_PRODUCTION_ACTIVATION_SHA=digest(a),UEBEN_PRODUCTION_ENABLED='verified-cutover')
    with self.assertRaises(ValueError):boot()
    run.assert_not_called();chown.assert_not_called()
 def test_paid_manifest_needs_exact_prior_cost_lock_and_config_lock(self):
  a=self.manifest(paid=True);self.assertEqual(parse_activation(json.dumps(a),digest(a)),a)
  changed={**a,'prior_cost_sha':None}
  for v,h in ((changed,digest(changed)),(a,'d'*64)):
   with self.assertRaises(ValueError):parse_activation(json.dumps(v),h)
 def test_disable_flag_blocks_valid_mock_before_touching_mount(self):
  a=self.manifest()
  with patch.dict(os.environ,{'UEBEN_PRODUCTION_ACTIVATION':json.dumps(a),'UEBEN_PRODUCTION_ACTIVATION_SHA':digest(a)},clear=True),patch('fly_production_boot.run') as run,patch('fly_production_boot.os.chown') as chown:
   with self.assertRaises(ValueError):boot()
   run.assert_not_called();chown.assert_not_called()
 def test_only_aggregate_read_only_audit(self):
  with tempfile.TemporaryDirectory() as d:
   root=Path(d);ledger=Pipeline(root/'novel-source-acceptance'/'ledger');ledger.close();month=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m');a=audit(root,month)
   self.assertEqual(set(a),{'scope_sha','receipt_sha','calls','actual_micros','reserved_micros','unsettled'});self.assertEqual(a['calls'],0);self.assertEqual(audit(root,month),a)
if __name__=='__main__':unittest.main()
