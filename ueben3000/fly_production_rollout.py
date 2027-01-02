"""One-time operator cutover after active route, owner and prior-cost receipts.
The old automation must already be paused and the exact existing Fly worker
stopped. Fetch only the independently locked private activation manifest,
stage the already-approved API key once, verify a bounded first tick, then arm
only that existing Machine hourly (the durable ledger limits admissions to
2 distinct sources in any 5-hour window). No other resources or public DNS.
"""
import hashlib,json,os,re,ssl,subprocess,time,urllib.request,urllib.error
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,GUEST,api,machine,verify,need
from fly_hosted_services_provision import metadata
from hosted_service_preflight import PRIVATE,MEMBER,FRONT,MEMBER_SCOPE,HEX,NoRedirect,ROLES,cfg
from cutover_guard import evaluate
from pipeline import digest
from drive_intake import config,fingerprint
EXPECTED_ACTIVATION='a298c5a13ecf7c9b8ba01b818880bfe29bc9b0c95ad4d91578c372a37fb5c424'
EXPECTED_PLAN='f24061ffcc9a6992535ee84ea49ade9ca7af95227c8aaee62497475a2f6c9924'
PRIOR={'UEBEN_STAGE_SERVICES','UEBEN_DRIVE_CONFIG','UEBEN_DRIVE_SERVICE_ACCOUNT','UEBEN_HOSTED_MEMBER_SERVICES'}
KEY='OPENAI_API_KEY'
def fly_cli_env():return {k:os.environ[k] for k in ('PATH','HOME','FLY_API_TOKEN','LANG') if k in os.environ}

def fetch_activation(stage_raw,locked=EXPECTED_ACTIVATION):
 sr=('history_receiver','review_worker','preview_write','preview_read')
 s=cfg(stage_raw,('format','origin','sites_dispatch','dot_review_public_pem',*sr),'ueben-stage-services-1','origin',PRIVATE)
 need(isinstance(s['review_worker'],str) and HEX.fullmatch(s['review_worker']) and isinstance(s['sites_dispatch'],str) and s['sites_dispatch'],'Missing private worker credential')
 url=PRIVATE+'/worker-rollout-activation'
 op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
 with op.open(urllib.request.Request(url,headers={'Authorization':'Bearer '+s['review_worker'],'OAI-Sites-Authorization':'Bearer '+s['sites_dispatch'],'Accept':'application/json','User-Agent':'Ueben3000ActiveProbe/1.0'},method='GET'),timeout=30) as r:
  need(r.status==200 and r.geturl()==url and 'no-store' in r.headers.get('Cache-Control','') and r.headers.get('X-Activation-SHA256')==locked,'Private transport receipt differs')
  raw=r.read(65537);need(len(raw)<=65536 and hashlib.sha256(raw).hexdigest()==locked,'Exact locked activation payload differs')
 a=json.loads(raw);need(a['format']=='ueben-production-activation-1' and digest(a)==locked and a['plan_sha']==EXPECTED_PLAN and a['deployment_sha']==MEMBER_SCOPE,'Unexpected approved activation')
 p=a['plan'];report=evaluate(p,a['receipts'],a['receipt_locks']);need(report['production_ready'] and not report['simulation'] and report['plan_sha']==EXPECTED_PLAN,'Actual locked prerequisites not verified')
 need(p['monthly_micros']==5000000 and p['per_source_micros']==2000000 and p['allow_paid'] is True and p['allow_publish'] is True and p['allow_scheduler_switch'] is True and p['frontend_origin']==FRONT and p['backend_origin']==p['publish_origin']==MEMBER,'Operator scope differs')
 return a,raw.decode('utf-8')

def provision_key(api_call,raw):
 need(isinstance(raw,str) and raw.startswith('sk-') and 20<len(raw)<4096 and not any(x.isspace() for x in raw),'Missing approved OpenAI API key')
 old=metadata(api_call('GET','/secrets'));need(set(old)==PRIOR,'Unexpected existing app credentials; reconcile without overwriting')
 result=api_call('POST','/secrets',{'values':{KEY:raw}});v=result.get('version') if isinstance(result,dict) else None
 need(type(v) is int and v>0,'Missing new secret version; reconcile without repeating write')
 ack=metadata(result);need(KEY in ack and set(ack)<=PRIOR|{KEY} and all(old[k]==x for k,x in ack.items() if k!=KEY),'Unexpected secret receipt; reconcile without repeat')
 after=metadata(api_call('GET','/secrets?min_version='+str(v)));need(set(after)==PRIOR|{KEY} and all(after[k]==x for k,x in old.items()) and after[KEY]==ack[KEY],'App secret metadata differs')
 return v,after

def expected_config(prior,image,raw,nonce=None,schedule=None):
 need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Exact code-only image required')
 need(schedule in (None,'hourly') and (nonce is None or re.fullmatch('[a-f0-9]{40}',nonce)),'Invalid schedule/nonce')
 env={**(prior.get('env') or {}),'UEBEN_PRODUCTION_ACTIVATION':raw,'UEBEN_PRODUCTION_ACTIVATION_SHA':EXPECTED_ACTIVATION,'UEBEN_PRODUCTION_ENABLED':'verified-cutover','UEBEN_PUBLISH_ORIGIN':MEMBER,'UEBEN_PREVIEW_ORIGIN':PRIVATE}
 env.pop('UEBEN_PRODUCTION_FIRST_NONCE',None)
 if nonce:env['UEBEN_PRODUCTION_FIRST_NONCE']=nonce
 cfg={**prior,'image':image,'files':[],'env':env}
 if schedule:cfg['schedule']=schedule
 else:cfg.pop('schedule',None)
 return cfg

def verify_config(m,want,image):
 c=m.get('config') or {};need(m.get('id')==MID and m.get('region')=='fra' and (m.get('image_ref')or{}).get('digest')==image.split('@')[1],'Unexpected production machine/image')
 need(not c.get('services') and not c.get('auto_destroy') and not c.get('files') and (c.get('restart')or{}).get('policy')=='no' and all((c.get('guest')or{}).get(k)==v for k,v in GUEST.items()) and len(c.get('mounts')or[])==1 and any(x.get('volume')==VID and x.get('path')=='/data' for x in c.get('mounts',[])),'Production resource scope changed')
 need(c.get('schedule')==want.get('schedule') and c.get('env')==want.get('env'),'Production environment or schedule differs')
 return c

def wait_config(want,image,states,seconds=180):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  m=machine();need(m.get('id')==MID,'Wrong production machine')
  actual=(m.get('image_ref')or{}).get('digest')
  if actual==image.split('@')[1] and m.get('state') in states:
   # An API update can be visible in the image before its schedule/env are
   # committed. Wait for the exact config; never start on a partial match.
   try:verify_config(m,want,image);return m
   except RuntimeError:pass
  elif actual not in (image.split('@')[1],OLD_IMAGE.split('@')[1]):raise RuntimeError('Unexpected machine image during update')
  time.sleep(3)
 raise RuntimeError('Production state wait exceeded deadline')

def result_valid(r):
 need(isinstance(r,dict) and set(r)=={'metadata','ingress','private','publication','monthly_reserved_micros','budget_status'},'Unexpected first tick receipt')
 need(r['metadata']=='checked' and r['budget_status']=='ready' and type(r['monthly_reserved_micros']) is int and 1835286<=r['monthly_reserved_micros']<=5000000,'Drive metadata or actual budget not ready')
 i=r['ingress'];need(i['mode']=='explicit_private_acquisition' and type(i['slots_at_start']) is int and 0<=i['slots_at_start']<=2 and i['upload_status']==i['drive_status']=='checked','Ingress readiness or quota differs')
 need(sum(x['planned'] for x in [i['upload'],i['drive']])<=i['slots_at_start'],'First tick exceeds distinct intake quota')
 for k in ('private','publication'):need(isinstance(r[k],dict) and all(type(v) is int and v>=0 for v in r[k].values()),'Nonaggregate tick result')
 need(not r['private'].get('review_transport_pending'),'Private review relay failed')
 return r

def main():
 nonce=os.environ.get('GITHUB_SHA','');image=os.environ.get('PRODUCTION_IMAGE','');need(re.fullmatch('[a-f0-9]{40}',nonce) and re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Exact rollout image/nonce required')
 a,raw=fetch_activation(os.environ.get('UEBEN_STAGE_SERVICES',''))
 need(fingerprint(config(os.environ.get('UEBEN_DRIVE_CONFIG','')))==a['plan']['drive_config_sha'],'Drive config fingerprint differs from approval')
 m=cfg(os.environ.get('UEBEN_HOSTED_MEMBER_SERVICES'),('format','backend_origin','frontend_origin','deployment_sha',*ROLES),'ueben-hosted-member-services-1','backend_origin',MEMBER);need(m['frontend_origin']==FRONT and m['deployment_sha']==MEMBER_SCOPE and all(HEX.fullmatch(m[k]) for k in ROLES) and len({m[k] for k in ROLES})==len(ROLES),'Member credential scope differs')
 need(api('GET').get('name')==APP,'Wrong app');ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
 need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources')
 v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
 before=machine();prior=verify(before);need(before.get('state')=='stopped' and not prior.get('files') and (before.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped original worker')
 if os.environ.get('UEBEN_ROLLOUT_KEY_ALREADY_STAGED')=='verified-prior-write':
  version=None;secret_digests=metadata(api('GET','/secrets'));need(set(secret_digests)==PRIOR|{KEY},'Previously staged key or prior roles differ')
  print('PRODUCTION_API_KEY_RECONCILED: existing approved key retained, no repeat write.',flush=True)
 else:
  version,secret_digests=provision_key(api,os.environ.get(KEY,''));print('PRODUCTION_API_KEY_STAGED: existing app secret digests unchanged; approved budget enforced in guest',flush=True)
 version_arg={} if version is None else {'min_secrets_version':version}
 current=machine();need(current.get('version')==before.get('version') and current.get('state')=='stopped' and verify(current)==prior,'Concurrent worker change; reconcile')
 first=expected_config(prior,image,raw,nonce);armed=expected_config(prior,image,raw,schedule='hourly');attempted=False;success=False
 try:
  attempted=True
  api('POST','/machines/'+MID,{'config':first,'skip_launch':True,'current_version':current['version'],**version_arg})
  staged=wait_config(first,image,{'stopped','created'});api('POST','/machines/'+MID+'/start')
  end=time.monotonic()+1500;receipt=None;prefix='PRODUCTION_FIRST_TICK '+nonce+' '
  while time.monotonic()<end:
   current=machine();verify_config(current,first,image)
   logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45,env=fly_cli_env())
   if logs.returncode==0:
    for line in logs.stdout.splitlines():
     if prefix in line:receipt=result_valid(json.loads(line.split(prefix,1)[1]));break
     if 'PRODUCTION_FIRST_TICK_FAILED '+nonce+' ' in line:
      d=line.split('PRODUCTION_FIRST_TICK_FAILED '+nonce+' ',1)[1].strip()
      if re.fullmatch('[A-Za-z0-9_<>:., -]{1,300}',d):print('PRODUCTION_FIRST_TICK_DIAGNOSTIC:',d,flush=True)
      raise RuntimeError('First guest tick failed')
   if receipt is not None:break
   time.sleep(10)
  need(receipt is not None,'No exact first-tick receipt; reconcile before arming')
  print('PRODUCTION_FIRST_TICK_VERIFIED:',json.dumps(receipt,sort_keys=True),flush=True)
  stopped=wait_config(first,image,{'stopped','created'},120)
  api('POST','/machines/'+MID,{'config':armed,'skip_launch':True,'current_version':stopped['version'],**version_arg})
  scheduled=wait_config(armed,image,{'stopped','created','starting','started'},120)
  need(metadata(api('GET','/secrets'))==secret_digests,'Secret metadata changed after rollout')
  success=True;print('PRODUCTION_SCHEDULE_ARMED: one existing Fly Machine, hourly boot; durable 2-source/5-hour fence; encrypted volume and approved caps retained.',flush=True)
 finally:
  if attempted and not success:
   current=machine()
   if (current.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1] and current.get('state')=='stopped':need(verify(current)==prior,'Original stopped configuration changed')
   else:
    # Never blindly restore if another operator changed the configuration.
    current_cfg=current.get('config') or {};which=armed if current_cfg.get('schedule')=='hourly' else first;verify_config(current,which,image)
    if current.get('state') not in ('stopped','created'):
     subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=fly_cli_env());current=wait_config(which,image,{'stopped'},90)
    api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True,'current_version':current['version'],**version_arg})
    end=time.monotonic()+180;restored=False
    while time.monotonic()<end:
     clean=machine()
     if clean.get('state') in ('stopped','created') and (clean.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1]:
      try:restored=verify(clean)==prior
      except RuntimeError:restored=False
      if restored:break
     time.sleep(3)
    need(restored,'Production rollback state not verified')
   need(metadata(api('GET','/secrets'))==secret_digests,'Secret metadata changed; reconcile')
   print('PRODUCTION_SCHEDULE_NOT_ARMED: original stopped configuration; durable ledger/volume and staged key retained.',flush=True)
if __name__=='__main__':main()
