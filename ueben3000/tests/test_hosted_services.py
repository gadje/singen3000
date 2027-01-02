"""Code-only tests: synthetic receipts validate interfaces but do not grant any real deployment."""
import copy,json,time,unittest
from unittest.mock import patch
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519
from pipeline import digest
from cutover_guard import GATES
from hosted_services import MEMBER_ROLES,parse_member_bundle,activate_member_scope,activate_private_recovery_scope,PRIVATE_STAGE_ORIGIN
from member_visibility_client import VisibilityClient,MemberReadback
from pipeline_publish import LiveReader
from review_recovery import fingerprint
from review_recovery_client import RecoveryRelay
FRONT='https://singen3000.com'
BACK='https://singen3000.stirringjade16.chatgpt.site'
class Response:
 def __init__(self,url,body,status=200,headers=None):self.url=url;self.body=body;self.status=status;self.headers=headers or {}
 def geturl(self):return self.url
 def read(self,n):return self.body[:n]
 def __enter__(self):return self
 def __exit__(self,*a):pass
class HostedServices(unittest.TestCase):
 def setUp(self):
  self.v={'format':'ueben-hosted-member-services-1','backend_origin':BACK,'frontend_origin':FRONT,'deployment_sha':'f'*64,**{r:str(i+1)*64 for i,r in enumerate(MEMBER_ROLES)}}
  self.p={'format':'ueben-cutover-plan-1','mode':'production_candidate','profile_sha':'a'*64,'drive_config_sha':'b'*64,'frontend_origin':FRONT,'backend_origin':BACK,'publish_origin':BACK,'monthly_micros':0,'per_source_micros':0,'allow_paid':False,'allow_publish':True,'allow_scheduler_switch':True}
 def scope(self,plan=None,exclude=None,kind='verified',bundle=None,locked=None):
  p=self.p if plan is None else plan;v=self.v if bundle is None else bundle;r={g:{'format':'ueben-cutover-receipt-1','gate':g,'plan_sha':digest(p),'evidence_sha':'c'*64,'kind':kind,'passed':True} for g in GATES if g!=exclude};h={g:digest(x) for g,x in r.items()}
  return activate_member_scope(json.dumps(v),p,r,h,locked_plan_sha=digest(p),locked_deployment_sha=locked or v['deployment_sha'])
 def test_bundle_strict_and_receipts(self):
  valid=parse_member_bundle(json.dumps(self.v));self.assertEqual(valid,self.v)
  for patch in [{'mutable_score_ids':['1']},{'member_readback':self.v['member_approval']},{'backend_origin':'https://example.com'},{'frontend_origin':BACK},{'deployment_sha':'0'*64}]:
   with self.assertRaises(ValueError):parse_member_bundle(json.dumps({**self.v,**patch}))
  for opt in [{'exclude':'owner_cutover_approval'},{'kind':'placeholder'},{'locked':'d'*64},{'plan':{**self.p,'allow_publish':False}},{'bundle':{**self.v,'backend_origin':'https://other.example.net'}}]:
   with self.assertRaises(ValueError):self.scope(**opt)
 def test_approval_scope_constructor_no_network_and_separate_role(self):
  scope=self.scope();self.assertNotIn(self.v['member_approval'],repr(scope))
  with self.assertRaises(ValueError):VisibilityClient(BACK,self.v['member_approval'])
  with self.assertRaises(ValueError):VisibilityClient(BACK,self.v['member_readback'],hosted_scope=scope)
  with self.assertRaises(ValueError):MemberReadback(BACK,FRONT,'9'*64,hosted_scope=scope)
  with self.assertRaises(ValueError):MemberReadback(BACK,'https://different.net',hosted_scope=scope)
  c=VisibilityClient(BACK,self.v['member_approval'],hosted_scope=scope);r=MemberReadback(BACK,FRONT,hosted_scope=scope)
  self.assertIs(c.hosted_scope,r.hosted_scope);self.assertIsNone(r.listen)
  slot={'source':'a'*64,'package':'b'*64,'proof_sha':'c'*64,'enabled':True}
  sent=[]
  def open_(req,**kw):
   sent.append(req);url=req.full_url
   if url.endswith('/worker-member-readback'):
    self.assertEqual(req.get_header('Authorization'),'Bearer '+self.v['member_readback']);self.assertIsNone(req.get_header('Origin'))
    body=json.loads(req.data);self.assertEqual(body,{k:slot[k] for k in ('source','package','proof_sha')});return Response(url,json.dumps({**body,'listen':'d'*64,'expiresAt':int(time.time()*1000)+60000}).encode(),201)
   self.assertEqual(req.get_header('Authorization'),'Bearer '+'d'*64);self.assertEqual(req.get_header('Origin'),FRONT);return Response(url,b'',204)
  with patch.object(r.opener,'open',side_effect=open_):
   r.mint(slot);self.assertEqual(r.listen,'d'*64);r.revoke();self.assertIsNone(r.listen)
  self.assertEqual(len(sent),2)
 def test_canonical_publication_readback_uses_scoped_machine_not_member(self):
  scope=self.scope();reader=LiveReader(BACK,hosted_scope=scope)
  def opened(req,**kw):
   self.assertEqual(req.full_url,BACK+'/worker-publication-readback?source='+'a'*64+'&package='+'b'*64)
   self.assertEqual(req.get_header('Authorization'),'Bearer '+self.v['publish']);self.assertIsNone(req.get_header('Origin'))
   return Response(req.full_url,b'{}')
  with patch.object(reader.opener,'open',side_effect=opened):self.assertEqual(reader.read('a'*64,scope.token('publish'),'b'*64),{})
  with self.assertRaises(ValueError):LiveReader(BACK,lambda:'private-choir-ticket',hosted_scope=scope)
 def test_recovery_independent_private_owner_pin(self):
  k=ed25519.Ed25519PrivateKey.generate().public_key();pub=k.public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
  b={'format':'ueben-private-recovery-binding-1','origin':PRIVATE_STAGE_ORIGIN,'deployment_sha':'a'*64,'owner_sha':fingerprint(k),'evidence_sha':'b'*64,'passed':True,'kind':'verified'}
  def authorize(q,lock=None):return activate_private_recovery_scope(binding=q,locked_binding_sha=lock or digest(q),owner_public_pem=pub,service_token='c'*64,platform_token='private-synthetic-dispatch')
  for patch_ in [{'owner_sha':'0'*64},{'kind':'placeholder'},{'origin':BACK}]:
   with self.assertRaises(ValueError):authorize({**b,**patch_})
  scope=authorize(b);relay=RecoveryRelay(PRIVATE_STAGE_ORIGIN,'c'*64,hosted_scope=scope)
  with self.assertRaises(ValueError):RecoveryRelay(BACK,'c'*64,hosted_scope=scope)
  with self.assertRaises(ValueError):RecoveryRelay(PRIVATE_STAGE_ORIGIN,'d'*64,hosted_scope=scope)
  def opened(req,**kw):
   self.assertEqual(req.get_header('Authorization'),'Bearer '+'c'*64)
   self.assertEqual(req.get_header('Oai-sites-authorization'),'Bearer private-synthetic-dispatch')
   return Response(req.full_url,b'{}')
  with patch.object(relay.opener,'open',side_effect=opened):self.assertEqual(relay.request('latest','e'*64),{})
if __name__=='__main__':unittest.main()
