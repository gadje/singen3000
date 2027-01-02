import json,unittest
import hosted_service_preflight as p
class Test(unittest.TestCase):
 def test_scoped_success_and_inactive_guard(self):
  v={'format':'ueben-hosted-member-services-1','backend_origin':p.MEMBER,'frontend_origin':p.FRONT,'deployment_sha':p.MEMBER_SCOPE,**{x:str(i+1)*64 for i,x in enumerate(p.ROLES)}}
  receipt={'format':'ueben-hosted-member-preflight-1','origin':p.MEMBER,'frontend':p.FRONT,'roles_distinct':True,'routes_active':False,'schema':dict.fromkeys(p.MR,True),'inventory':{'complete':True,'split':0,'approved':0,'legacy':0},'edge_digest':'a'*64}
  def fetch(url,key):self.assertEqual(url,p.MEMBER+'/worker-hosted-preflight');self.assertEqual(key,v['member_approval']);return receipt
  self.assertTrue(p.member(json.dumps(v),fetch)['routes_inactive'])
  receipt['routes_active']=True
  with self.assertRaises(ValueError):p.member(json.dumps(v),fetch)
  with self.assertRaises(ValueError):p.member(json.dumps({**v,'backend_origin':'https://elsewhere.com'}),fetch)
 def test_private_stage_preserves_disabled_recovery(self):
  roles=('history_receiver','review_worker','preview_write','preview_read')
  v={'format':'ueben-stage-services-1','origin':p.PRIVATE,'sites_dispatch':'synthetic-only','dot_review_public_pem':'unused public test key',**{x:str(i+1)*64 for i,x in enumerate(roles)}}
  def fetch(url,key,dispatch):
   self.assertEqual((url,key,dispatch),(p.PRIVATE+'/worker-recovery-preflight',v['review_worker'],v['sites_dispatch']));return {'format':'ueben-private-recovery-preflight-1','origin':p.PRIVATE,'deployment_pin_ok':True,'owner_public_pin_ok':True,'recovery_active':False,'schema':dict.fromkeys(p.RR,True)}
  self.assertTrue(p.recovery(json.dumps(v),fetch)['private_recovery_ready'])
if __name__=='__main__':unittest.main()
