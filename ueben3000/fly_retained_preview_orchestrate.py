"""One exact stopped Fly staged machine boot; no new resources/secrets.

Run only after the stable staging bundle and review recipient are verified.
Boot is request-only until the encrypted exact existing input is available.
No automated source/production queue, no providers, no publication.
"""
import json,os,re,secrets,subprocess,time
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need

def main():
    image=os.environ.get('STAGING_IMAGE','')
    need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected overlay image')
    need(api('GET').get('name')==APP,'Wrong app')
    ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
    need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected staging resources')
    v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
    rows=api('GET','/secrets').get('secrets',[]);need({x.get('name') for x in rows}=={'UEBEN_STAGE_SERVICES','UEBEN_DRIVE_CONFIG'},'Expected stable stage-only secrets; no provider credentials')
    m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref') or {}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped original image')
    nonce=secrets.token_hex(16);cfg={**prior,'image':image,'files':[],'env':{**(prior.get('env') or {}),'UEBEN_TEST_RUN_NONCE':nonce}}
    req=re.compile(r'RETAINED_PREVIEW_INPUT_REQUESTED:'+nonce+r' ([a-f0-9]{64})')
    completed='RETAINED_PREVIEW_ACCEPTED:'+nonce+' 8 stems; 932 notes; exact private browser controls; retained queue unchanged; no publication'
    attempted=False
    try:
        # Machine version prevents concurrent preflight/update race. The
        # only transient environment key is a non-secret run nonce.
        attempted=True
        api('POST','/machines/'+MID,{'config':cfg,'skip_launch':True,'current_version':m['version']})
        staged=wait_state({'stopped','created'},180)
        need((staged.get('image_ref') or {}).get('digest')==image.split('@')[1] and verify(staged).get('env',{}).get('UEBEN_TEST_RUN_NONCE')==nonce,'Staged image/nonce differs')
        api('POST','/machines/'+MID+'/start')
        deadline=time.monotonic()+900;result=None
        while time.monotonic()<deadline:
            current=machine();verify(current)
            need((current.get('image_ref') or {}).get('digest')==image.split('@')[1],'Unexpected machine image')
            logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
            if logs.returncode==0:
                match=req.search(logs.stdout)
                if match:
                    print('RETAINED_PREVIEW_INPUT_REQUESTED:',match.group(1),flush=True);result='request';break
                if completed in logs.stdout:
                    print('RETAINED_PREVIEW_ACCEPTED: 8 stems; 932 notes; exact private browser controls; retained queue unchanged; no publication',flush=True);result='accepted';break
                if 'RETAINED_PREVIEW_FAILED:'+nonce in logs.stdout:raise RuntimeError('Guest reported bounded private acceptance failure')
            time.sleep(8)
        need(result is not None,'No exact run-scoped result; reconcile without repeating effects')
    finally:
        if attempted:
            current=machine();verify(current);actual=(current.get('image_ref') or {}).get('digest')
            # If the update never took effect, leave original stopped. If a
            # competing update occurred, do not overwrite it blindly.
            if actual==OLD_IMAGE.split('@')[1] and current.get('state')=='stopped':
                print('STAGING_RESTORED: original stopped image unchanged',flush=True)
            else:
                need(actual==image.split('@')[1] and verify(current).get('env',{}).get('UEBEN_TEST_RUN_NONCE')==nonce,'Unexpected concurrent machine change; reconcile')
                if current.get('state') not in ('stopped','created'):
                    subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    current=wait_state({'stopped'},90)
                api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True,'current_version':current['version']})
                clean=wait_state({'stopped','created'},180)
                need((clean.get('image_ref') or {}).get('digest')==OLD_IMAGE.split('@')[1] and not verify(clean).get('files') and verify(clean).get('env',{})==(prior.get('env') or {}),'Original stopped configuration not restored')
                print('STAGING_RESTORED: stopped original image; queue and volume retained',flush=True)
if __name__=='__main__':main()
