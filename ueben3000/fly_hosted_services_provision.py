"""Stage ONE stable app secret and verify both inactive HTTPS services in a
short, code-only Fly guest. No queue, score, render, publication or scheduler
effects. On any failure restore the original stopped worker image/config.
"""
import json,os,re,subprocess,time,hashlib
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
from hosted_service_preflight import cfg,MEMBER,FRONT,MEMBER_SCOPE,ROLES,HEX
KEY='UEBEN_HOSTED_MEMBER_SERVICES'
def metadata(response):
    rows=response.get('secrets') if isinstance(response,dict) else None
    need(isinstance(rows,list),'Missing secret metadata; reconcile')
    result={}
    for x in rows:
        need(isinstance(x,dict) and isinstance(x.get('name'),str) and x['name'] not in result and isinstance(x.get('digest'),str) and bool(x['digest']),'Invalid secret metadata; reconcile')
        result[x['name']]=x['digest']
    return result
def validate(raw):
    need(isinstance(raw,str) and 0<len(raw)<16384,'Missing bounded member bundle')
    v=cfg(raw,('format','backend_origin','frontend_origin','deployment_sha',*ROLES),'ueben-hosted-member-services-1','backend_origin',MEMBER)
    need(v['frontend_origin']==FRONT and v['deployment_sha']==MEMBER_SCOPE,'Member bundle deployment scope differs')
    need(all(isinstance(v[k],str) and HEX.fullmatch(v[k]) for k in ROLES) and len({v[k] for k in ROLES})==len(ROLES),'Distinct worker roles required')
    return json.dumps(v,separators=(',',':'),sort_keys=True)
def provision(api_call,raw):
    canonical=validate(raw)
    previous=metadata(api_call('GET','/secrets'))
    need({'UEBEN_STAGE_SERVICES','UEBEN_DRIVE_CONFIG','UEBEN_DRIVE_SERVICE_ACCOUNT'}<=set(previous),'Existing verified stage/Drive secrets missing')
    need(KEY not in previous,'Hosted member secret already exists; reconcile without overwriting')
    result=api_call('POST','/secrets',{'values':{KEY:canonical}})
    version=result.get('version') if isinstance(result,dict) else None
    need(type(version) is int and version>0,'Missing secret write version; reconcile without repeating write')
    ack=metadata(result)
    need(KEY in ack and set(ack)<=set(previous)|{KEY} and all(previous[k]==v for k,v in ack.items() if k!=KEY),'Unexpected secret write receipt; reconcile without repeating write')
    after=metadata(api_call('GET','/secrets?min_version='+str(version)))
    need(set(after)==set(previous)|{KEY} and all(after[k]==v for k,v in previous.items()) and after[KEY]==ack[KEY],'App secret metadata differs; reconcile without repeating write')
    return version
def main():
    nonce=os.environ.get('GITHUB_SHA','');need(re.fullmatch(r'[a-f0-9]{40}',nonce),'Missing exact probe nonce')
    image=os.environ.get('STAGING_IMAGE','');need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected staging image')
    need(api('GET').get('name')==APP,'Wrong app')
    ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
    need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources')
    v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
    m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped code-only staging machine')
    version=provision(api,os.environ.get('UEBEN_HOSTED_MEMBER_SERVICES',''))
    print('HOSTED_MEMBER_SECRET_STAGED: existing app secret digests unchanged; one new key; version',version,flush=True)
    after=machine();need(after.get('version')==m.get('version') and after.get('state')=='stopped' and verify(after)==prior,'Staging machine changed; stop without touching configuration')
    attempted=False
    try:
        attempted=True
        api('POST','/machines/'+MID,{'config':{**prior,'image':image,'files':[]},'skip_launch':True,'current_version':m['version'],'min_secrets_version':version})
        staged=wait_state({'stopped','created'},180);need((staged.get('image_ref')or{}).get('digest')==image.split('@')[1],'Unexpected overlay image')
        api('POST','/machines/'+MID+'/start')
        deadline=time.monotonic()+180;verified=False
        prefix='HOSTED_PREFLIGHT_GUEST_VERIFIED '+nonce+' '
        while time.monotonic()<deadline:
            current=machine();verify(current)
            logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
            if logs.returncode==0:
                for line in logs.stdout.splitlines():
                    if prefix in line:
                        data=json.loads(line.split(prefix,1)[1]);need(data.get('member_bundle_present') is True and data.get('owner_public_pin_ok') is True and data.get('schema_ready') is True and data.get('routes_inactive') is True and data.get('recovery_inactive') is True,'Guest scope verification differs')
                        print('FLY_HOSTED_PREFLIGHT_VERIFIED: both inactive HTTPS services; no score or paid work.',flush=True);verified=True;break
                    if 'HOSTED_PREFLIGHT_GUEST_FAILED '+nonce in line:raise RuntimeError('Guest reported failed scoped preflight')
            if verified:break
            # The short guest may stop before logs arrive; keep polling bounded.
            time.sleep(6)
        need(verified,'Actual guest verification did not finish in bound')
    finally:
        if attempted:
            current=machine();verify(current)
            if current.get('state') not in ('stopped','created'):
                subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);wait_state({'stopped'},90)
            api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True,'current_version':machine()['version'],'min_secrets_version':version})
            clean=wait_state({'stopped','created'},180);need(verify(clean)==prior and (clean.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Original stopped code-only machine not restored')
            print('STAGING_RESTORED: stopped; original code-only image and encrypted volume retained; hosted service secret staged.',flush=True)
if __name__=='__main__':main()
