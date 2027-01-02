"""Read-only exact service probes. No score/audio requests, Fly boots or paid API.

The worker bundle is stable configuration only; secret values are never logged.
Missing optional member bundle is reported without attempting network access.
"""
import json,os,re,ssl,urllib.request,urllib.error,hashlib
MEMBER='https://singen3000.stirringjade16.chatgpt.site'
FRONT='https://singen3000.com'
PRIVATE='https://ueben3000-publish-staging.stirringjade16.chatgpt.site'
MEMBER_SCOPE='20688e71e7e94fb7cf3e956b160bb385bda7bc97f85f08aaa2759b619a409a3d'
ROLES=('upload_intake','member_approval','member_readback','publish','revision','source_register')
MR={'score_queue','player_slots','member_upload_receipts','member_api_sessions','member_api_readback_scopes','member_api_attempts','member_api_approved_sources','member_visibility_proofs','member_visible_slots','member_visibility_rollbacks','member_visibility_withdrawals'}
RR={'review_relay','review_recovery_versions'}
HEX=re.compile(r'[a-f0-9]{64}\Z')
class NoRedirect(urllib.request.HTTPRedirectHandler):
 def redirect_request(self,*a,**kw):return None
def check(condition,message):
 if not condition:raise ValueError(message)
def cfg(raw,keys,fmt,origin_key,origin):
 try:v=json.loads(raw)
 except (TypeError,ValueError):raise ValueError('Invalid service bundle JSON') from None
 check(isinstance(v,dict) and set(v)==set(keys) and v.get('format')==fmt and v.get(origin_key)==origin,'Unexpected exact service scope')
 return v
def request(url,secret,dispatch=None):
 check(url in (MEMBER+'/worker-hosted-preflight',PRIVATE+'/worker-recovery-preflight'),'Unexpected read-only path')
 check(isinstance(secret,str) and HEX.fullmatch(secret),'Invalid scoped service credential')
 headers={'Authorization':'Bearer '+secret,'Accept':'application/json','User-Agent':'Ueben3000ReadOnlyPreflight/1.0'}
 if dispatch:
  check(isinstance(dispatch,str) and len(dispatch)<4096 and not any(c.isspace() for c in dispatch),'Invalid Site service access')
  headers['OAI-Sites-Authorization']='Bearer '+dispatch
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
 try:
  with op.open(urllib.request.Request(url,headers=headers,method='GET'),timeout=30) as resp:
   check(resp.status==200 and resp.geturl()==url and 'no-store' in resp.headers.get('Cache-Control',''),'Unexpected preflight response')
   body=resp.read(16385);check(len(body)<=16384,'Oversized preflight receipt')
 except urllib.error.HTTPError as ex:raise RuntimeError('Preflight HTTP '+str(ex.code)) from None
 except urllib.error.URLError:raise RuntimeError('Preflight connection failed') from None
 return json.loads(body)
def member(raw,fetch=request):
 v=cfg(raw,('format','backend_origin','frontend_origin','deployment_sha',*ROLES),'ueben-hosted-member-services-1','backend_origin',MEMBER)
 check(v['frontend_origin']==FRONT and v['deployment_sha']==MEMBER_SCOPE,'Member service scope differs')
 check(all(isinstance(v[k],str) and HEX.fullmatch(v[k]) for k in ROLES) and len({v[k] for k in ROLES})==len(ROLES),'Distinct member roles required')
 r=fetch(MEMBER+'/worker-hosted-preflight',v['member_approval'])
 check(r['format']=='ueben-hosted-member-preflight-1' and r['origin']==MEMBER and r['frontend']==FRONT and r['roles_distinct'] is True and r['routes_active'] is False,'Member backend not inactive and scoped')
 check(set(r['schema'])==MR and all(x is True for x in r['schema'].values()) and r['inventory']['complete'] is True,'Member schema or inventory incomplete')
 i=r['inventory'];check(set(i)=={'complete','split','approved','legacy'} and all(type(i[k]) is int and i[k]>=0 for k in ('split','approved','legacy')),'Invalid aggregate inventory')
 check(isinstance(r['edge_digest'],str) and HEX.fullmatch(r['edge_digest']),'Expected verified Site edge identity observed')
 return {'member_bundle_present':True,'schema_ready':True,'routes_inactive':True,'split':i['split'],'approved':i['approved'],'legacy':i['legacy']}
def recovery(raw,fetch=request):
 roles=('history_receiver','review_worker','preview_write','preview_read')
 v=cfg(raw,('format','origin','sites_dispatch','dot_review_public_pem',*roles),'ueben-stage-services-1','origin',PRIVATE)
 check(all(isinstance(v[k],str) and HEX.fullmatch(v[k]) for k in roles) and len({v[k] for k in roles})==len(roles),'Distinct private stage roles required')
 r=fetch(PRIVATE+'/worker-recovery-preflight',v['review_worker'],v['sites_dispatch'])
 check(r['format']=='ueben-private-recovery-preflight-1' and r['origin']==PRIVATE and r['deployment_pin_ok'] is True and r['owner_public_pin_ok'] is True and r['recovery_active'] is False,'Private recovery pin or inactive state failed')
 check(set(r['schema'])==RR and all(x is True for x in r['schema'].values()),'Private recovery schema incomplete')
 return {'private_recovery_ready':True,'owner_public_pin_ok':True,'recovery_inactive':True}
def main():
 try:
  result=recovery(os.environ.get('UEBEN_STAGE_SERVICES'))
  member_raw=os.environ.get('UEBEN_HOSTED_MEMBER_SERVICES')
  result.update(member(member_raw) if member_raw else {'member_bundle_present':False})
  print('UEBEN_HOSTED_PREFLIGHT_VERIFIED '+json.dumps(result,sort_keys=True,separators=(',',':')))
 except (ValueError,RuntimeError,KeyError,TypeError):
  # No response body, secret, personal data or source paths in output.
  print('UEBEN_HOSTED_PREFLIGHT_FAILED scoped read-only check did not verify')
  raise SystemExit(1) from None
if __name__=='__main__':main()
