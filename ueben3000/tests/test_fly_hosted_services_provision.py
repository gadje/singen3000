import json,unittest
from fly_hosted_services_provision import provision,KEY
from hosted_service_preflight import ROLES,MEMBER,FRONT,MEMBER_SCOPE
class Test(unittest.TestCase):
 def setUp(self):
  self.v={'format':'ueben-hosted-member-services-1','backend_origin':MEMBER,'frontend_origin':FRONT,'deployment_sha':MEMBER_SCOPE,**{r:str(i+1)*64 for i,r in enumerate(ROLES)}}
  self.old={k:'digest'+str(i) for i,k in enumerate(['UEBEN_STAGE_SERVICES','UEBEN_DRIVE_CONFIG','UEBEN_DRIVE_SERVICE_ACCOUNT','OPENAI_API_KEY'])}
 def test_write_only_new_role_preserve_all_previous(self):
  calls=[];new={**self.old,KEY:'new-digest'}
  def api(method,path,payload=None):
   calls.append((method,path))
   if method=='POST':
    self.assertEqual(set(payload['values']),{KEY});self.assertEqual(json.loads(payload['values'][KEY]),self.v)
    return {'version':42,'secrets':[{'name':KEY,'digest':new[KEY]}]}
   return {'secrets':[{'name':k,'digest':v} for k,v in (new if 'min_version' in path else self.old).items()]}
  self.assertEqual(provision(api,json.dumps(self.v)),42);self.assertEqual(calls,[('GET','/secrets'),('POST','/secrets'),('GET','/secrets?min_version=42')])
 def test_existing_key_and_bad_scope_never_write(self):
  def api(method,path,payload=None):
   self.assertEqual(method,'GET');return {'secrets':[{'name':k,'digest':v} for k,v in {**self.old,KEY:'x'}.items()]}
  with self.assertRaises(RuntimeError):provision(api,json.dumps(self.v))
  with self.assertRaises((RuntimeError,ValueError)):provision(api,json.dumps({**self.v,'backend_origin':'https://example.com'}))
 def test_changed_existing_digest_after_write_holds(self):
  def api(method,path,payload=None):
   if method=='POST':return {'version':42,'secrets':[{'name':KEY,'digest':'new'}]}
   v={**self.old,KEY:'new','UEBEN_STAGE_SERVICES':'changed'} if 'min_version' in path else self.old
   return {'secrets':[{'name':k,'digest':x} for k,x in v.items()]}
  with self.assertRaises(RuntimeError):provision(api,json.dumps(self.v))
if __name__=='__main__':unittest.main()
