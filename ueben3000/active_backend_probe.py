"""Read-only actual hosted-cutover probes. No score, audio, or paid calls.

Only aggregate checks/digests leave the process. Existing member uploads are
counted, not downloaded or logged. Exact role credentials remain private.
"""
import hashlib,json,os,ssl,urllib.request,urllib.error,secrets
from hosted_service_preflight import MEMBER,FRONT,PRIVATE,MEMBER_SCOPE,MR,RR,ROLES,HEX,cfg,check,NoRedirect
from drive_intake import config,fingerprint
PLAN='f24061ffcc9a6992535ee84ea49ade9ca7af95227c8aaee62497475a2f6c9924'
DRIVE='16f0c94777c5142e8817219e56a8a903017468e211db2e283036affe0be53b20'

def call(origin,path,status,*,method='GET',role=None,dispatch=None,headers=None,data=None,parse=False,gate=False):
 check(origin in (MEMBER,PRIVATE) and path.startswith('/') and not path.startswith('//'),'unexpected origin/path')
 h={'User-Agent':'Ueben3000ActiveProbe/1.0','Accept':'application/json',**(headers or {})}
 if role:h['Authorization']='Bearer '+role
 if dispatch:h['OAI-Sites-Authorization']='Bearer '+dispatch
 url=origin+path
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
 try:r=op.open(urllib.request.Request(url,method=method,headers=h,data=data),timeout=30)
 except urllib.error.HTTPError as ex:r=ex
 with r:
  check(r.geturl()==url and r.status==status,f'{path.split("?")[0]} unexpected status {r.status} (expected {status})')
  # Platform-level denied spoof may not have application cache headers.
  if gate or parse:check('no-store' in r.headers.get('Cache-Control',''),'missing private no-store')
  if gate:
   data=r.read(1024*1024);check(b'Choir password' in data,'legacy password gate differs');return None
  if parse:
   data=r.read(256*1024+1);check(len(data)<=256*1024,'oversized probe response');return json.loads(data)
  return {k.lower():v for k,v in r.headers.items() if k.lower() in ('access-control-allow-origin','cache-control')}

def main():
 m=cfg(os.environ.get('UEBEN_HOSTED_MEMBER_SERVICES'),('format','backend_origin','frontend_origin','deployment_sha',*ROLES),'ueben-hosted-member-services-1','backend_origin',MEMBER)
 check(m['frontend_origin']==FRONT and m['deployment_sha']==MEMBER_SCOPE and all(isinstance(m[k],str) and HEX.fullmatch(m[k]) for k in ROLES) and len({m[k] for k in ROLES})==len(ROLES),'wrong member scope')
 sr=('history_receiver','review_worker','preview_write','preview_read')
 s=cfg(os.environ.get('UEBEN_STAGE_SERVICES'),('format','origin','sites_dispatch','dot_review_public_pem',*sr),'ueben-stage-services-1','origin',PRIVATE)
 check(all(isinstance(s[k],str) and HEX.fullmatch(s[k]) for k in sr),'wrong private roles')
 raw=os.environ.get('UEBEN_DRIVE_CONFIG','');f=fingerprint(config(raw));check(f==DRIVE,'actual stable Drive fingerprint differs')
 p=call(MEMBER,'/worker-hosted-preflight',200,role=m['member_approval'],parse=True)
 check(p['format']=='ueben-hosted-member-preflight-1' and p['origin']==MEMBER and p['frontend']==FRONT and p['routes_active'] is True and p['roles_distinct'] is True and set(p['schema'])==MR and all(p['schema'].values()) and p['inventory']['complete'] is True and p['inventory']['split']==p['inventory']['approved'],'active schema/slots mismatched')
 check(HEX.fullmatch(p['edge_digest'] or ''),'missing edge receipt')
 fwd=call(MEMBER,'/worker-hosted-preflight',200,role=m['member_approval'],headers={'X-Forwarded-For':'203.0.113.1','OAI-Authenticated-User-Id':'synthetic-spoof'},parse=True)
 check(fwd['edge_digest']==p['edge_digest'],'spoof changed trusted edge identity')
 call(MEMBER,'/worker-hosted-preflight',403,role=m['member_approval'],headers={'CF-Connecting-IP':'203.0.113.2'})
 for path in ('/','/library','/brigg-fair','/harmony','/rhythm','/melody'):call(MEMBER,path,200,gate=True)
 for path in ('/pieces','/scores'):call(MEMBER,path,401)
 call(MEMBER,'/pieces',405,method='POST',data=b'{}')
 call(MEMBER,'/score-job',405,method='POST',headers={'X-Action':'Published'},data=b'{}')
 call(MEMBER,'/review-recovery',404)
 cors=call(MEMBER,'/v1/session',204,method='OPTIONS',headers={'Origin':FRONT,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type'})
 check(cors.get('access-control-allow-origin')==FRONT,'exact CORS denied')
 call(MEMBER,'/v1/session',403,method='OPTIONS',headers={'Origin':'https://example.net','Access-Control-Request-Method':'POST'})
 call(MEMBER,'/v1/session',401,method='POST',headers={'Origin':FRONT,'Content-Type':'application/json'},data=json.dumps({'password':'technical-invalid-'+secrets.token_hex(16)}).encode())
 call(MEMBER,'/v1/catalogue',401,headers={'Origin':FRONT})
 call(MEMBER,'/worker-upload-intake?action=list',403)
 call(MEMBER,'/worker-upload-intake?action=list',403,role=m['member_approval'])
 u=call(MEMBER,'/worker-upload-intake?action=list',200,role=m['upload_intake'],parse=True);check(u['format']=='ueben-upload-intake-list-1' and isinstance(u['uploads'],list),'invalid member upload listing')
 technical=hashlib.sha256(b'nonexistent rollout technical scope').hexdigest();pkg=hashlib.sha256(b'nonexistent rollout technical package').hexdigest();prev=hashlib.sha256(b'nonexistent previous technical package').hexdigest();rev=hashlib.sha256(b'nonexistent technical revision').hexdigest()
 call(MEMBER,'/member-visibility?action=status&source='+technical,404,role=m['member_approval'])
 call(MEMBER,'/worker-publication-readback?source='+technical+'&package='+pkg,404,role=m['publish'])
 call(MEMBER,'/worker-publication-readback?source='+technical+'&package='+pkg,401,role=m['member_readback'])
 call(MEMBER,'/worker-member-readback',400,method='POST',role=m['member_readback'],headers={'Content-Type':'application/json'},data=b'{}')
 call(MEMBER,'/source-register',415,role=m['source_register'])
 call(MEMBER,'/render-publish?action=status',409,role=m['publish'],headers={'X-Source-SHA256':technical,'X-Package-SHA256':pkg})
 call(MEMBER,'/revision-publish?action=status',404,role=m['revision'],headers={'X-Source-SHA256':technical,'X-Package-SHA256':pkg,'X-Previous-Package':prev,'X-Refresh-Revision':rev})
 p2=call(PRIVATE,'/worker-recovery-preflight',200,role=s['review_worker'],dispatch=s['sites_dispatch'],parse=True)
 check(p2['format']=='ueben-private-recovery-preflight-1' and p2['origin']==PRIVATE and p2['deployment_pin_ok'] is True and p2['owner_public_pin_ok'] is True and p2['recovery_active'] is True and set(p2['schema'])==RR and all(p2['schema'].values()),'private recovery not active/verified')
 call(PRIVATE,'/review-recovery?action=status&id='+technical+'&version=1',409,role=s['review_worker'],dispatch=s['sites_dispatch'])
 call(PRIVATE,'/worker-rollout-activation',404,role=s['review_worker'],dispatch=s['sites_dispatch'])
 print('ACTIVE_BACKEND_VERIFIED:',json.dumps({'drive_config_sha':f,'plan_sha':PLAN,'legacy_static_gate':True,'exact_member_routes':True,'existing_split':p['inventory']['split'],'existing_approved':p['inventory']['approved'],'existing_legacy_r2':p['inventory']['legacy'],'queued_receipts':len(u['uploads']),'edge_spoof_rejected':True,'private_recovery_ready':True,'activation_manifest_inactive':True},sort_keys=True),flush=True)
if __name__=='__main__':
 try:main()
 except (ValueError,RuntimeError,KeyError,TypeError) as e:
  # Messages are our fixed assertion strings; never print HTTP response bodies or tokens.
  print('ACTIVE_BACKEND_NOT_VERIFIED:',str(e) if isinstance(e,ValueError) else type(e).__name__,flush=True);raise SystemExit(1) from None
