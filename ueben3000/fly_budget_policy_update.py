"""Update only the already-running production worker budget, not the original
cutover, user credentials, rights, queue, public site or schedule cadence.
Use a locked private policy and zero-generation budget-only guest audit before
restoring the exact hourly schedule. Never stop an active render.
"""
import hashlib,json,os,re,ssl,subprocess,time,urllib.request
from fly_finalize_repair_orchestrate import APP,MID,VID,GUEST,api,machine,need
from fly_hosted_services_provision import metadata
from hosted_service_preflight import PRIVATE,MEMBER,MEMBER_SCOPE,HEX,NoRedirect,cfg
from pipeline import digest
from cutover_guard import evaluate
from budget_policy import validate_policy

PRIOR_IMAGE='registry.fly.io/ueben3000-renderer@sha256:8d2d14354783de95062311cdfdf5439b8a27654b309011386a67dc7023ab7b66'
ACTIVATION_SHA='a298c5a13ecf7c9b8ba01b818880bfe29bc9b0c95ad4d91578c372a37fb5c424'
EXPECTED_POLICY_SHA='adf9d393f67c6dfb39f36d69ee85658d2fcca35d75d32f680e34537fa3bc1564'
SECRET_NAMES={'UEBEN_STAGE_SERVICES','UEBEN_DRIVE_CONFIG','UEBEN_DRIVE_SERVICE_ACCOUNT','UEBEN_HOSTED_MEMBER_SERVICES','OPENAI_API_KEY'}

def fly_cli_env():return {k:os.environ[k] for k in ('PATH','HOME','FLY_API_TOKEN','LANG') if k in os.environ}

def fetch_policy(stage_raw,plan):
 sr=('history_receiver','review_worker','preview_write','preview_read')
 s=cfg(stage_raw,('format','origin','sites_dispatch','dot_review_public_pem',*sr),'ueben-stage-services-1','origin',PRIVATE)
 need(isinstance(s['review_worker'],str) and HEX.fullmatch(s['review_worker']) and isinstance(s['sites_dispatch'],str) and s['sites_dispatch'],'Missing private worker credential')
 url=PRIVATE+'/worker-budget-policy';op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
 with op.open(urllib.request.Request(url,headers={'Authorization':'Bearer '+s['review_worker'],'OAI-Sites-Authorization':'Bearer '+s['sites_dispatch'],'Accept':'application/json','User-Agent':'Ueben3000BudgetPolicy/1.0'},method='GET'),timeout=30) as r:
  need(r.geturl()==url and r.status==200 and 'no-store' in r.headers.get('Cache-Control','') and r.headers.get('X-Budget-Policy-SHA256')==EXPECTED_POLICY_SHA,'Private budget transport differs')
  b=r.read(4097);need(len(b)<=4096 and hashlib.sha256(b).hexdigest()==EXPECTED_POLICY_SHA,'Budget decision hash differs')
 return validate_policy(json.loads(b),plan,deployment_sha=MEMBER_SCOPE,locked_sha=EXPECTED_POLICY_SHA)

def verified_config(m,image,want=None):
 c=m.get('config') or {};need(m.get('id')==MID and m.get('region')=='fra' and (m.get('image_ref')or{}).get('digest')==image.split('@')[1],'Unexpected machine/image')
 need(not c.get('services') and not c.get('auto_destroy') and not c.get('files') and (c.get('restart')or{}).get('policy')=='no' and all((c.get('guest')or{}).get(k)==v for k,v in GUEST.items()) and len(c.get('mounts')or[])==1 and any(x.get('volume')==VID and x.get('path')=='/data' for x in c.get('mounts',[])),'Production resource scope changed')
 if want is not None:need(c.get('schedule')==want.get('schedule') and c.get('env')==want.get('env'),'Machine schedule or config differs')
 return c

def wait_state(want,image,allowed,seconds=180):
 end=time.monotonic()+seconds
 while time.monotonic()<end:
  m=machine();need(m.get('id')==MID,'Wrong production machine')
  if (m.get('image_ref')or{}).get('digest')==image.split('@')[1] and m.get('state') in allowed:
   try:verified_config(m,image,want);return m
   except RuntimeError:pass
  time.sleep(3)
 raise RuntimeError('Machine state/config readback exceeded deadline')

def prepare_configs(prior,image,nonce):
 need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image) and re.fullmatch('[a-f0-9]{40}',nonce),'Exact update scope missing')
 e=prior.get('env') or {};need(prior.get('schedule')=='hourly' and e.get('UEBEN_PRODUCTION_ENABLED')=='verified-cutover' and e.get('UEBEN_PRODUCTION_ACTIVATION_SHA')==ACTIVATION_SHA and e.get('UEBEN_PUBLISH_ORIGIN')==MEMBER and e.get('UEBEN_PREVIEW_ORIGIN')==PRIVATE,'Unexpected existing production scope')
 a=json.loads(e['UEBEN_PRODUCTION_ACTIVATION']);r=evaluate(a['plan'],a['receipts'],a['receipt_locks']);need(digest(a)==ACTIVATION_SHA and r['production_ready'] and not r['simulation'] and a['deployment_sha']==MEMBER_SCOPE,'Original cutover activation differs')
 armed={**prior,'image':image,'env':{**e,'UEBEN_BUDGET_POLICY_ENDPOINT_ENABLED':'1'}}
 audit={**armed,'env':{**armed['env'],'UEBEN_BUDGET_UPDATE_ONLY':'1','UEBEN_BUDGET_UPDATE_NONCE':nonce}};audit.pop('schedule',None)
 return a['plan'],audit,armed

def verify_receipt(r,policy):
 need(isinstance(r,dict) and set(r)=={'mode','month','monthly_micros','per_source_micros','reserved_before_micros','reserved_micros','policy_sha','paid_calls'} and r['mode']=='budget_update_only' and r['policy_sha']==EXPECTED_POLICY_SHA and r['monthly_micros']==policy['monthly_micros'] and r['per_source_micros']==policy['per_source_micros'],'Actual approved budget differs')
 need(r['month']>=policy['effective_month'] and r['paid_calls']==0 and type(r['reserved_micros']) is int and r['reserved_micros']==r['reserved_before_micros'] and r['reserved_micros']>=1835286,'Existing reserved amount changed or paid work occurred')
 return r

def main():
 nonce=os.environ.get('GITHUB_SHA','');image=os.environ.get('BUDGET_IMAGE','');need(re.fullmatch('[a-f0-9]{40}',nonce) and re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Exact budget image/nonce missing')
 need(api('GET').get('name')==APP,'Wrong app');ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
 need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources')
 v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
 secrets=metadata(api('GET','/secrets'));need(set(secrets)==SECRET_NAMES,'Unexpected existing secret names; do not modify')
 m=machine();prior=verified_config(m,PRIOR_IMAGE);need(prior.get('schedule')=='hourly','Production schedule is not active')
 plan,audit,armed=prepare_configs(prior,image,nonce);policy=fetch_policy(os.environ.get('UEBEN_STAGE_SERVICES',''),plan)
 # Never stop a running production tick; wait for its natural end.
 stopped=wait_state(prior,PRIOR_IMAGE,{'stopped','created'},900);attempted=False;success=False
 try:
  attempted=True
  api('POST','/machines/'+MID,{'config':audit,'skip_launch':True,'current_version':stopped['version']})
  wait_state(audit,image,{'stopped','created'});api('POST','/machines/'+MID+'/start')
  end=time.monotonic()+300;receipt=None;prefix='PRODUCTION_BUDGET_APPLIED '+nonce+' '
  while time.monotonic()<end:
   current=machine();verified_config(current,image,audit)
   logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45,env=fly_cli_env())
   if logs.returncode==0:
    for line in logs.stdout.splitlines():
     if prefix in line:receipt=verify_receipt(json.loads(line.split(prefix,1)[1]),policy);break
     if 'PRODUCTION_BUDGET_FAILED '+nonce+' ' in line:
      d=line.split('PRODUCTION_BUDGET_FAILED '+nonce+' ',1)[1].strip()
      if re.fullmatch('[A-Za-z0-9_<>:., -]{1,300}',d):print('BUDGET_UPDATE_DIAGNOSTIC:',d,flush=True)
      raise RuntimeError('Budget-only guest failed')
   if receipt is not None:break
   time.sleep(6)
  need(receipt is not None,'No exact budget-only receipt; reconcile')
  print('PRODUCTION_BUDGET_VERIFIED:',json.dumps(receipt,sort_keys=True),flush=True)
  stopped=wait_state(audit,image,{'stopped','created'},120);api('POST','/machines/'+MID,{'config':armed,'skip_launch':True,'current_version':stopped['version']})
  renewed=wait_state(armed,image,{'stopped','created','starting','started'},120);need(metadata(api('GET','/secrets'))==secrets,'App secret metadata changed')
  success=True;print('PRODUCTION_BUDGET_SCHEDULE_RESTORED: same encrypted volume and hourly schedule; updated budget-only ledger, no paid calls or queue changes.',flush=True)
 finally:
  if attempted and not success:
   current=machine();actual=(current.get('image_ref')or{}).get('digest')
   if actual==PRIOR_IMAGE.split('@')[1]:verified_config(current,PRIOR_IMAGE,prior)
   else:
    if actual!=image.split('@')[1]:raise RuntimeError('Concurrent image change; reconcile before altering')
    which=armed if (current.get('config')or{}).get('schedule')=='hourly' else audit;verified_config(current,image,which)
    if current.get('state') not in ('stopped','created'):
     # Only our explicitly no-render budget audit may be stopped. Never stop
     # a regular scheduled tick if a later arm partially succeeded.
     need(which is audit,'New hourly worker already active; reconcile without stopping')
     subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL,env=fly_cli_env());current=wait_state(audit,image,{'stopped'},90)
    api('POST','/machines/'+MID,{'config':prior,'skip_launch':True,'current_version':current['version']});wait_state(prior,PRIOR_IMAGE,{'stopped','created','starting','started'},180)
   need(metadata(api('GET','/secrets'))==secrets,'Secret metadata changed; reconcile')
   print('BUDGET_UPDATE_NOT_CONFIRMED: previous hourly schedule/config preserved; budget ledger may be reconciled, no paid calls.',flush=True)
if __name__=='__main__':main()
