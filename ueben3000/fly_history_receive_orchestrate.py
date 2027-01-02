"""Import reviewed history into private staging, verify metadata, restore image."""
import os,re,subprocess,time,hashlib,json
from pathlib import Path
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
IMPORT=re.compile(r'HISTORY_IMPORT_VERIFIED: ([a-f0-9]{64})')
KEY=re.compile(r'REVIEW_WORKER_PUBLIC_KEY_READY: (\d+) ([a-f0-9]{64})')
from drive_intake import config
REFRESH=re.compile(r'DRIVE_METADATA_REFRESH_VERIFIED: (\d+) folders; (\d+) PDF records; no score download or job launch')
def provision_version(api_call,stage_raw,drive_raw):
 # Machines API OpenAPI: POST /secrets sets only named keys and returns
 # the app secret version. Pass that exact version at top level on update.
 # Never log the responses: the write response may contain secret values.
 keys={'UEBEN_STAGE_SERVICES','UEBEN_DRIVE_CONFIG'}
 need(isinstance(stage_raw,str) and 0<len(stage_raw)<16384,'Missing stage credential')
 c=json.loads(stage_raw);roles=('history_receiver','review_worker','preview_write','preview_read')
 need(set(c)=={'format','origin','sites_dispatch','dot_review_public_pem',*roles}
      and c['format']=='ueben-stage-services-1' and c['origin']=='https://ueben3000-publish-staging.stirringjade16.chatgpt.site'
      and all(isinstance(c[k],str) and re.fullmatch('[a-f0-9]{64}',c[k]) for k in roles)
      and len({c[k] for k in roles})==len(roles)
      and isinstance(c['sites_dispatch'],str) and bool(c['sites_dispatch'])
      and isinstance(c['dot_review_public_pem'],str) and c['dot_review_public_pem'].startswith('-----BEGIN PUBLIC KEY-----\n'),'Invalid stage credential')
 d=config(drive_raw)
 initial=api_call('GET','/secrets')
 need(isinstance(initial,dict) and initial.get('secrets')==[],'Existing or unknown app secrets; reconcile instead of overwriting or applying unrelated changes')
 values={'UEBEN_STAGE_SERVICES':json.dumps(c,separators=(',',':')),'UEBEN_DRIVE_CONFIG':json.dumps(d,separators=(',',':'))}
 result=api_call('POST','/secrets',{'values':values})
 version=result.get('version') if isinstance(result,dict) else None
 need(type(version) is int and version>0,'Missing secret write version; reconcile without repeating write')
 rows=result.get('secrets',[])
 need(isinstance(rows,list) and len(rows)==len(keys) and set(x.get('name') for x in rows)==keys and all(x.get('digest') for x in rows),'Unexpected secret write receipt; reconcile without repeating write')
 expected={x['name']:x['digest'] for x in rows}
 observed=api_call('GET','/secrets?min_version='+str(version))
 rows=observed.get('secrets',[]) if isinstance(observed,dict) else []
 need(len(rows)==len(keys) and {x.get('name'):x.get('digest') for x in rows}==expected,'Secret metadata differs; reconcile without repeating write')
 return version
def main():
 image=os.environ.get('STAGING_IMAGE','');need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected staging image')
 need(api('GET').get('name')==APP,'Wrong app');ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
 need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources');v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
 m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped code-only staging machine')
 # Perform exactly one app-targeted operation only after all resource preflight.
 version=provision_version(api,os.environ.get("UEBEN_STAGE_SERVICES",""),os.environ.get("UEBEN_DRIVE_CONFIG",""))
 after=machine();need(after.get("version")==m.get("version") and after.get("state")=="stopped" and verify(after)==prior,"Staging configuration changed; reconcile")
 try:
  api('POST','/machines/'+MID,{'config':{**prior,'image':image,'files':[]},'skip_launch':True,'current_version':m['version'],'min_secrets_version':version});staged=wait_state({'stopped','created'},180);need((staged.get('image_ref')or{}).get('digest')==image.split('@')[1],'Unexpected overlay image')
  api('POST','/machines/'+MID+'/start');deadline=time.monotonic()+240;verified=False
  while time.monotonic()<deadline:
   m=machine();verify(m);res=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
   if res.returncode==0:
    a=IMPORT.findall(res.stdout);b=REFRESH.findall(res.stdout);k=KEY.findall(res.stdout)
    if a and b and k:
     need(0<int(b[-1][0])<=100 and int(b[-1][1])<=3000,'Invalid metadata summary');print('HISTORY_IMPORT_VERIFIED:',a[-1],flush=True);print('DRIVE_METADATA_REFRESH_VERIFIED:',b[-1][0],'folders;',b[-1][1],'PDF records; no score download or job launch',flush=True);size,digest=k[-1];need(500<int(size)<2048,'Invalid public key size')
     dest=Path(os.environ['RUNNER_TEMP'])/'review-worker-public.pem';need(not dest.exists(),'Review key export already exists')
     copied=subprocess.run(['flyctl','sftp','get','/data/review-worker-private/review-worker-public.pem',str(dest),'--machine',MID,'-a',APP,'--quiet'],capture_output=True,text=True,timeout=60)
     need(copied.returncode==0 and dest.is_file() and dest.stat().st_size==int(size),'Public key export incomplete')
     raw=dest.read_bytes();need(raw.startswith(b'-----BEGIN PUBLIC KEY-----\n') and hashlib.sha256(raw).hexdigest()==digest,'Public key export differs')
     print('REVIEW_WORKER_PUBLIC_KEY_VERIFIED:',digest,flush=True);verified=True;break
   need(m.get('state')!='stopped','Guest stopped before history confirmation');time.sleep(10)
  need(verified,'No bounded history/metadata confirmation')
 finally:
  current=machine();verify(current)
  if current.get('state') not in ('stopped','created'):
   subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);wait_state({'stopped'},90)
  api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True,'current_version':machine()['version'],'min_secrets_version':version});clean=wait_state({'stopped','created'},180);need(not verify(clean).get('files') and (clean.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Original staging configuration not restored');print('STAGING_RESTORED: stopped; code-only image and volume retained.',flush=True)
if __name__=='__main__':main()
