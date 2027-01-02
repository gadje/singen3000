"""One private paid trial boot. No Fly secret mutations or plaintext config."""
import base64,hashlib,json,os,re,secrets,subprocess,time
from pathlib import Path
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
from fly_drive_authorized_orchestrate import digests,PRIOR,NEW
from paid_trial_key import encode_key
CAP=2_000_000
PUB_SHA='bd826bfd0aef5fcea329ca228674e93ea3a85f29844c42b6b276418f434bf88e'
KEY_PATH='/run/ueben-paid-trial-key.enc'
def main():
    image=os.environ.get('STAGING_IMAGE','');need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected staging image')
    need(api('GET').get('name')==APP,'Wrong app')
    ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
    need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected staging resources')
    v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
    m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref') or {}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped original image')
    existing=digests(api('GET','/secrets'),PRIOR|{NEW})
    pub=(Path(__file__).parent/'paid-trial-recipient.public.pem').read_bytes();need(hashlib.sha256(pub).hexdigest()==PUB_SHA,'Fly recipient pin differs')
    nonce=secrets.token_hex(16);raw=encode_key(os.environ.pop('OPENAI_API_KEY',''),nonce,pub)
    cfg={**prior,'image':image,'files':[{'guest_path':KEY_PATH,'raw_value':base64.b64encode(raw).decode('ascii')}],'env':{**(prior.get('env') or {}),'UEBEN_TEST_RUN_NONCE':nonce}}
    attempted=False
    try:
        attempted=True
        api('POST','/machines/'+MID,{'config':cfg,'skip_launch':True,'current_version':m['version']})
        staged=wait_state({'stopped','created'},180)
        need((staged.get('image_ref') or {}).get('digest')==image.split('@')[1] and verify(staged).get('env',{}).get('UEBEN_TEST_RUN_NONCE')==nonce and len(verify(staged).get('files',[]))==1 and verify(staged)['files'][0].get('guest_path')==KEY_PATH,'Staged image/nonce/credential file differs')
        api('POST','/machines/'+MID+'/start')
        marker=re.compile('PAID_TRIAL_RESULT:'+nonce+r' (\{[^\n]+\})');failure=re.compile('PAID_TRIAL_FAILED:'+nonce+r' ([A-Za-z0-9_]{1,100})')
        deadline=time.monotonic()+3300;done=False
        while time.monotonic()<deadline:
            current=machine();verify(current);need((current.get('image_ref') or {}).get('digest')==image.split('@')[1],'Unexpected machine image')
            logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
            if logs.returncode==0:
                match=marker.search(logs.stdout)
                if match:
                    result=json.loads(match.group(1));need(set(result)=={'states','calls','actual_micros','reserved_micros','unsettled','reviews'},'Unexpected trial summary')
                    need(all(type(result[k]) is int and result[k]>=0 for k in ('calls','actual_micros','reserved_micros','unsettled')) and result['actual_micros']<=result['reserved_micros']<=CAP,'Invalid paid trial cost')
                    need(set(result['states'])=={'source','rights','layout','transcribe','verify'} and all(x in ('pending','done','held','reconcile','running') for x in result['states'].values()),'Invalid stage state')
                    need(all(k in result['states'] and re.fullmatch('[a-f0-9]{64}',v) for k,v in result['reviews'].items()),'Invalid review receipt')
                    print('PAID_TRIAL_VERIFIED:',json.dumps(result,sort_keys=True),flush=True);done=True;break
                bad=failure.search(logs.stdout)
                if bad:print('PAID_TRIAL_DIAGNOSTIC:',bad.group(1),flush=True);raise RuntimeError('Guest reported trial failure; reconcile ledger before retrying')
            time.sleep(12)
        need(done,'No bounded trial summary; reconcile')
    finally:
        if attempted:
            current=machine();verify(current);actual=(current.get('image_ref') or {}).get('digest')
            if actual==OLD_IMAGE.split('@')[1] and current.get('state')=='stopped':
                print('STAGING_RESTORED: original stopped image unchanged',flush=True)
            else:
                need(actual==image.split('@')[1] and verify(current).get('env',{}).get('UEBEN_TEST_RUN_NONCE')==nonce,'Unexpected concurrent machine change; reconcile')
                if current.get('state') not in ('stopped','created'):
                    subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                    current=wait_state({'stopped'},90)
                api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True,'current_version':current['version']})
                clean=wait_state({'stopped','created'},180);need((clean.get('image_ref') or {}).get('digest')==OLD_IMAGE.split('@')[1] and not verify(clean).get('files') and verify(clean).get('env',{})==(prior.get('env') or {}),'Original stopped configuration not restored')
                print('STAGING_RESTORED: original stopped image; encrypted key attachment removed; queue and volume retained',flush=True)
            need(digests(api('GET','/secrets'),PRIOR|{NEW})==existing,'Existing Fly secret metadata changed')
if __name__=='__main__':main()
