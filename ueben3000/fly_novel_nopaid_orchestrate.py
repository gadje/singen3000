"""Boot exactly the stopped private Fly volume, no API key or secret edits."""
import json,os,re,secrets,subprocess,time
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
from fly_drive_authorized_orchestrate import digests,PRIOR,NEW
CAP=2_000_000
STAGES={'source','rights','layout','transcribe','verify','compile','display','render','audio_qa','package','stage_player','publish','live_verify'}
def main():
    image=os.environ.get('STAGING_IMAGE','');flag=os.environ.get('UEBEN_TRIAL_ENABLE_PREVIEW','0');repair_flag=os.environ.get('UEBEN_TRIAL_CONTEXT_REPAIR','0')
    need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image) and flag in ('0','1') and repair_flag in ('0','1'),'Unexpected staging scope')
    need(not any(os.environ.get(k) for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','UEBEN_PUBLISH_SECRET','UEBEN_REVISION_SECRET')),'Unexpected non-staging credentials')
    need(api('GET').get('name')==APP,'Wrong app')
    ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
    need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected staging resources')
    v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
    existing=digests(api('GET','/secrets'),PRIOR|{NEW})
    m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref') or {}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped original image')
    nonce=secrets.token_hex(16);cfg={**prior,'image':image,'files':[],'env':{**(prior.get('env') or {}),'UEBEN_TEST_RUN_NONCE':nonce,'UEBEN_TRIAL_ENABLE_PREVIEW':flag,'UEBEN_TRIAL_CONTEXT_REPAIR':repair_flag}}
    attempted=False
    try:
        attempted=True
        api('POST','/machines/'+MID,{'config':cfg,'skip_launch':True,'current_version':m['version']})
        staged=wait_state({'stopped','created'},180)
        need((staged.get('image_ref') or {}).get('digest')==image.split('@')[1] and verify(staged).get('env',{}).get('UEBEN_TEST_RUN_NONCE')==nonce and verify(staged).get('env',{}).get('UEBEN_TRIAL_ENABLE_PREVIEW')==flag and verify(staged).get('env',{}).get('UEBEN_TRIAL_CONTEXT_REPAIR')==repair_flag and not verify(staged).get('files'),'Staged image/scope differs')
        api('POST','/machines/'+MID+'/start')
        marker=re.compile('NOVEL_NOPAID_RESULT:'+nonce+r' (\{[^\n]+\})');failure=re.compile('NOVEL_NOPAID_FAILED:'+nonce+r' ([A-Za-z0-9_]{1,100})')
        done=False;deadline=time.monotonic()+3500
        while time.monotonic()<deadline:
            current=machine();verify(current);need((current.get('image_ref') or {}).get('digest')==image.split('@')[1],'Unexpected machine image')
            logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
            if logs.returncode==0:
                match=marker.search(logs.stdout)
                if match:
                    result=json.loads(match.group(1))
                    need(set(result)=={'states','calls','actual_micros','reserved_micros','unsettled','reviews','counts','native_queue_unchanged','preview_enabled','qa_counts'},'Unexpected trial summary')
                    need(all(type(result[k]) is int and result[k]>=0 for k in ('calls','actual_micros','reserved_micros','unsettled')) and result['actual_micros']<=result['reserved_micros']<=CAP and result['unsettled']==0,'Unexpected paid ledger')
                    need(set(result['states'])==STAGES and result['states']['publish']==result['states']['live_verify']=='pending' and all(v in ('pending','done','held','reconcile','running') for v in result['states'].values()),'Unexpected stage state')
                    need(result['native_queue_unchanged'] is True and result['preview_enabled']==(flag=='1'),'Trial scope differs')
                    need(all(k in STAGES and re.fullmatch('[a-f0-9]{64}',v) for k,v in result['reviews'].items()),'Invalid review receipt')
                    need(isinstance(result['counts'],dict) and all(isinstance(k,str) and re.fullmatch('[a-z_]{1,40}',k) and type(v) is int and 0<=v<=100 for k,v in result['counts'].items()),'Invalid stage counts')
                    qa=result['qa_counts']
                    keys={'stems','notes','sustained_silent','sustained_pitch_or_periodicity','short_checked','short_flags','rest_noise_samples','connection_flags','peak_failures'}
                    need((qa is None and result['states']['audio_qa']!='held') or (result['states']['audio_qa']=='held' and isinstance(qa,dict) and set(qa)==keys and all(type(v) is int and v>=0 for v in qa.values())),'Unexpected QA diagnostic scope')
                    print('NOVEL_NOPAID_VERIFIED:',json.dumps(result,sort_keys=True),flush=True);done=True;break
                bad=failure.search(logs.stdout)
                if bad:print('NOVEL_NOPAID_DIAGNOSTIC:',bad.group(1),flush=True);raise RuntimeError('Guest reported private continuation failure; reconcile')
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
                print('STAGING_RESTORED: original stopped image; no credential attachment; queue and volume retained',flush=True)
            need(digests(api('GET','/secrets'),PRIOR|{NEW})==existing,'Existing Fly secret metadata changed')
if __name__=='__main__':main()
