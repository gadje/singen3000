"""Read-only private manifest transport receipt; no Fly or provider credentials."""
import os,json,ssl,urllib.request,urllib.error,hashlib
from hosted_service_preflight import PRIVATE,HEX,cfg,NoRedirect,check
EXPECTED='a298c5a13ecf7c9b8ba01b818880bfe29bc9b0c95ad4d91578c372a37fb5c424'
def fetch(s,path,ua):
 h={'Authorization':'Bearer '+s['review_worker'],'OAI-Sites-Authorization':'Bearer '+s['sites_dispatch'],'Accept':'application/json'}
 if ua:h['User-Agent']=ua
 url=PRIVATE+path;op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
 try:r=op.open(urllib.request.Request(url,headers=h,method='GET'),timeout=30)
 except urllib.error.HTTPError as ex:r=ex
 with r:
  raw=r.read(65537);sha=hashlib.sha256(raw).hexdigest();return {'status':r.status,'no_store':'no-store' in r.headers.get('Cache-Control',''),'lock_header_matches':r.headers.get('X-Activation-SHA256')==EXPECTED,'exact_body_matches':sha==EXPECTED,'bytes':len(raw)}
if __name__=='__main__':
 s=cfg(os.environ.get('UEBEN_STAGE_SERVICES'),('format','origin','sites_dispatch','dot_review_public_pem','history_receiver','review_worker','preview_write','preview_read'),'ueben-stage-services-1','origin',PRIVATE)
 a=fetch(s,'/worker-recovery-preflight','Ueben3000ActiveProbe/1.0');b=fetch(s,'/worker-rollout-activation','Ueben3000ActiveProbe/1.0');c=fetch(s,'/worker-rollout-activation',None)
 print('PRIVATE_ACTIVATION_TRANSPORT_PROBE:',json.dumps({'recovery':a,'explicit_ua':b,'default_ua':c},sort_keys=True));check(a['status']==200 and b['status']==200 and b['no_store'] and b['lock_header_matches'] and b['exact_body_matches'],'Exact private activation transport not verified')
