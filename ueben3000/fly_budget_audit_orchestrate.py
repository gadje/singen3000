"""One read-only aggregate cost audit on the exact stopped private Fly worker.

No application secrets changed, no score acquisition, API calls or scheduling.
Restores original machine config and leaves the encrypted volume intact.
"""
import json,os,re,subprocess,time
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
from fly_hosted_services_provision import metadata

def main():
    nonce=os.environ.get('GITHUB_SHA','');image=os.environ.get('STAGING_IMAGE','')
    need(re.fullmatch('[a-f0-9]{40}',nonce) and re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Exact code-only audit scope required')
    need(api('GET').get('name')==APP,'Wrong app')
    ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
    need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources')
    v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
    existing=metadata(api('GET','/secrets'));need('OPENAI_API_KEY' not in existing and 'UEBEN_HOSTED_MEMBER_SERVICES' in existing,'Audit cannot have paid access and must follow verified service provisioning')
    m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped original worker')
    cfg={**prior,'image':image,'files':[],'env':{**(prior.get('env') or {}),'UEBEN_BUDGET_AUDIT_NONCE':nonce}}
    attempted=False
    try:
        attempted=True
        api('POST','/machines/'+MID,{'config':cfg,'skip_launch':True,'current_version':m['version']})
        staged=wait_state({'stopped','created'},180);need((staged.get('image_ref')or{}).get('digest')==image.split('@')[1] and verify(staged).get('env',{}).get('UEBEN_BUDGET_AUDIT_NONCE')==nonce,'Audit overlay differs')
        api('POST','/machines/'+MID+'/start')
        deadline=time.monotonic()+180;result=None;prefix='PRIOR_BUDGET_AUDIT '+nonce+' '
        while time.monotonic()<deadline:
            current=machine();verify(current);need((current.get('image_ref')or{}).get('digest')==image.split('@')[1],'Unexpected machine image')
            logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
            if logs.returncode==0:
                for line in logs.stdout.splitlines():
                    if prefix in line:result=json.loads(line.split(prefix,1)[1]);break
                    if 'PRIOR_BUDGET_AUDIT_FAILED:' in line:raise RuntimeError('Read-only audit failed')
            if result is not None:break
            time.sleep(6)
        need(isinstance(result,dict) and set(result)=={'scope_sha','receipt_sha','calls','actual_micros','reserved_micros','unsettled'} and all(isinstance(result[k],str) and re.fullmatch('[a-f0-9]{64}',result[k]) for k in ('scope_sha','receipt_sha')) and all(type(result[k]) is int and result[k]>=0 for k in ('calls','actual_micros','reserved_micros','unsettled')) and result['actual_micros']<=result['reserved_micros'] and result['unsettled']<=result['calls'],'Unexpected aggregate cost audit receipt')
        print('PRIOR_BUDGET_AUDIT_VERIFIED:',json.dumps(result,sort_keys=True),flush=True)
    finally:
        if attempted:
            current=machine();verify(current);actual=(current.get('image_ref')or{}).get('digest')
            if actual==OLD_IMAGE.split('@')[1] and current.get('state')=='stopped':
                need(verify(current)==prior,'Original stopped configuration changed')
            else:
                need(actual==image.split('@')[1] and verify(current).get('env',{}).get('UEBEN_BUDGET_AUDIT_NONCE')==nonce,'Concurrent machine configuration changed; reconcile')
                if current.get('state') not in ('stopped','created'):
                    subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);current=wait_state({'stopped'},90)
                api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True,'current_version':current['version']})
                clean=wait_state({'stopped','created'},180);need(verify(clean)==prior and (clean.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Original stopped configuration not restored')
            need(metadata(api('GET','/secrets'))==existing,'Existing Fly secret metadata changed')
            print('BUDGET_AUDIT_STAGING_RESTORED: stopped; original configuration, volume, and secret digests retained.',flush=True)
if __name__=='__main__':main()
