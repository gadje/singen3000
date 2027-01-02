"""Pure orchestration checks; no network, real credentials or authorized sources."""
import unittest,os
from unittest.mock import patch
from fly_production_rollout import expected_config,provision_key,result_valid,PRIOR,KEY,EXPECTED_ACTIVATION,main,FRONT,PRIVATE,MEMBER_SCOPE,ROLES
class Rollout(unittest.TestCase):
 def test_single_schedule_and_explicit_cutover(self):
  old={'image':'prior','env':{'SAFE':'retained'},'mounts':[{'volume':'technical'}]};image='registry.fly.io/ueben3000-renderer@sha256:'+'1'*64
  first=expected_config(old,image,'technical manifest','2'*40);armed=expected_config(old,image,'technical manifest',schedule='hourly')
  self.assertNotIn('schedule',first);self.assertEqual(first['env']['UEBEN_PRODUCTION_FIRST_NONCE'],'2'*40);self.assertEqual(armed['schedule'],'hourly');self.assertNotIn('UEBEN_PRODUCTION_FIRST_NONCE',armed['env']);self.assertEqual(armed['env']['UEBEN_PRODUCTION_ACTIVATION_SHA'],EXPECTED_ACTIVATION);self.assertEqual(armed['env']['UEBEN_PREVIEW_ORIGIN'],PRIVATE);self.assertEqual(armed['mounts'],old['mounts']);self.assertEqual(old['env'],{'SAFE':'retained'})
 def test_add_one_key_preserve_existing_and_refuse_overwrite(self):
  calls=[];prior={k:'digest-'+str(i) for i,k in enumerate(sorted(PRIOR))};after={**prior,KEY:'newdigest'}
  def api(method,path,body=None):
   calls.append((method,path));d=prior if path=='/secrets' and method=='GET' else after
   return {'version':42,'secrets':[{'name':k,'digest':v} for k,v in d.items()]}
  self.assertEqual(provision_key(api,'sk-'+'x'*40),(42,after));self.assertEqual(calls,[('GET','/secrets'),('POST','/secrets'),('GET','/secrets?min_version=42')])
  def existing(*args):return {'secrets':[{'name':k,'digest':v} for k,v in after.items()]}
  with self.assertRaises(RuntimeError):provision_key(existing,'sk-'+'x'*40)
 def test_main_checks_manifest_drive_and_member_bundle_before_first_api(self):
  member={'frontend_origin':FRONT,'deployment_sha':MEMBER_SCOPE,**{r:str(i+1)*64 for i,r in enumerate(ROLES)}}
  class Stop(Exception):pass
  with patch.dict(os.environ,{'GITHUB_SHA':'a'*40,'PRODUCTION_IMAGE':'registry.fly.io/ueben3000-renderer@sha256:'+'1'*64}),patch('fly_production_rollout.fetch_activation',return_value=({'plan':{'drive_config_sha':'a'*64}},'fixture')),patch('fly_production_rollout.config'),patch('fly_production_rollout.fingerprint',return_value='a'*64),patch('fly_production_rollout.cfg',return_value=member) as parse,patch('fly_production_rollout.api',side_effect=Stop) as api:
   with self.assertRaises(Stop):main()
   parse.assert_called_once();api.assert_called_once_with('GET')
 def test_budget_and_quota_rejected(self):
  r={'metadata':'checked','budget_status':'ready','monthly_reserved_micros':1835286,'ingress':{'mode':'explicit_private_acquisition','slots_at_start':2,'upload_status':'checked','drive_status':'checked','upload':{'planned':1},'drive':{'planned':1}},'private':{'held':1},'publication':{}}
  self.assertEqual(result_valid(r),r)
  for bad in [{**r,'monthly_reserved_micros':5000001},{**r,'budget_status':'held'},{**r,'ingress':{**r['ingress'],'drive':{'planned':2}}}]:
   with self.assertRaises(RuntimeError):result_valid(bad)
if __name__=='__main__':unittest.main()
