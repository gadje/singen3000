"""One exact Drive metadata-only staging boot; add only dedicated Viewer identity."""
import json,os,re,secrets,subprocess,time,sys
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
from drive_identity import parse_service_account
PRIOR={'UEBEN_STAGE_SERVICES','UEBEN_DRIVE_CONFIG'}
NEW='UEBEN_DRIVE_SERVICE_ACCOUNT'
def digests(response,expected):
    rows=response.get('secrets',[]) if isinstance(response,dict) else []
    need(len(rows)==len(expected) and {r.get('name') for r in rows}==expected and all(isinstance(r.get('digest'),str) and r['digest'] for r in rows),'Unexpected secret metadata; reconcile')
    return {r['name']:r['digest'] for r in rows}
def provision(api_call,raw):
    parsed=parse_service_account(raw)
    before=digests(api_call('GET','/secrets'),PRIOR)
    result=api_call('POST','/secrets',{'values':{NEW:json.dumps(parsed,separators=(',',':'))}})
    version=result.get('version') if isinstance(result,dict) else None
    need(type(version) is int and version>0,'Missing added secret version; reconcile without repeating write')
    # Bulk set responses may list only the requested keys or all current keys.
    names={r.get('name') for r in result.get('secrets',[])}
    need(names in ({NEW},PRIOR|{NEW}),'Unexpected added secret receipt; reconcile without repeating write')
    added=digests(result,names)
    if names==PRIOR|{NEW}:need(all(added[k]==before[k] for k in PRIOR),'Prior credentials changed; reconcile')
    observed=digests(api_call('GET','/secrets?min_version='+str(version)),PRIOR|{NEW})
    need(all(observed[k]==before[k] for k in PRIOR) and observed[NEW]==added[NEW],'Prior or new secret metadata differs; reconcile without repeating write')
    return version
def main():
    image=os.environ.get('STAGING_IMAGE','');need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected staging image')
    need(api('GET').get('name')==APP,'Wrong app')
    ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
    need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected staging resources')
    v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
    m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref') or {}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped original image')
    novel=sys.argv[1:]==['--novel-source-existing'];existing=novel or sys.argv[1:]==['--metadata-only-existing']
    need(existing or len(sys.argv)==1,'Unknown orchestration mode')
    # An earlier proven secret write already completed. Reconcile only the
    # exact three names/digests, never repeat the write or apply new values.
    existing_digests=digests(api('GET','/secrets'),PRIOR|{NEW}) if existing else None
    version=None if existing else provision(api,os.environ.get(NEW,''))
    secrets_version={} if version is None else {'min_secrets_version':version}
    after=machine();need(after.get('version')==m.get('version') and after.get('state')=='stopped' and verify(after)==prior,'Concurrent machine change; reconcile')
    nonce=secrets.token_hex(16);cfg={**prior,'image':image,'files':[],'env':{**(prior.get('env') or {}),'UEBEN_TEST_RUN_NONCE':nonce}}
    marker_name='NOVEL_SOURCE_REVIEW_READY:' if novel else 'DRIVE_AUTHORIZED_METADATA_PROOF:'
    marker=re.compile(marker_name+nonce+r' (\{[^\n]+\})')
    attempted=False
    try:
        attempted=True
        api('POST','/machines/'+MID,{'config':cfg,'skip_launch':True,'current_version':m['version'],**secrets_version})
        staged=wait_state({'stopped','created'},180)
        need((staged.get('image_ref') or {}).get('digest')==image.split('@')[1] and verify(staged).get('env',{}).get('UEBEN_TEST_RUN_NONCE')==nonce,'Staged image/nonce differs')
        api('POST','/machines/'+MID+'/start')
        deadline=time.monotonic()+300;verified=False
        while time.monotonic()<deadline:
            current=machine();verify(current)
            need((current.get('image_ref') or {}).get('digest')==image.split('@')[1],'Unexpected machine image')
            logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
            if logs.returncode==0:
                match=marker.search(logs.stdout)
                if match:
                    result=json.loads(match.group(1))
                    if novel:
                        need(set(result)=={'rights','layout'} and all(isinstance(v,str) and re.fullmatch('[a-f0-9]{64}',v) for v in result.values()),'Unexpected novel source review receipt')
                        print('NOVEL_SOURCE_REVIEW_VERIFIED:',json.dumps(result,sort_keys=True),flush=True)
                    else:
                        need(set(result)=={'folders','pdf_records','downloaded_scores','queued_scores'} and 0<result['folders']<=100 and 0<result['pdf_records']<=3000 and result['downloaded_scores']==result['queued_scores']==0,'Unexpected metadata proof')
                        print('DRIVE_AUTHORIZED_METADATA_VERIFIED:',json.dumps(result,sort_keys=True),flush=True)
                    verified=True;break
                failure_name='NOVEL_SOURCE_REVIEW_FAILED:' if novel else 'DRIVE_AUTHORIZED_METADATA_FAILED:'
                failure=re.search(failure_name+nonce+r' ([A-Za-z0-9_:-]{1,100})',logs.stdout)
                if failure:
                    print('DRIVE_AUTHORIZED_METADATA_DIAGNOSTIC:',failure.group(1),flush=True)
                    raise RuntimeError('Guest reported read-only metadata proof failure')
            time.sleep(8)
        need(verified,'No exact run-scoped metadata proof; reconcile')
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
                api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True,'current_version':current['version'],**secrets_version})
                clean=wait_state({'stopped','created'},180)
                need((clean.get('image_ref') or {}).get('digest')==OLD_IMAGE.split('@')[1] and not verify(clean).get('files') and verify(clean).get('env',{})==(prior.get('env') or {}),'Original stopped configuration not restored')
                print('STAGING_RESTORED: stopped original image; queue and volume retained',flush=True)
            if existing:need(digests(api('GET','/secrets'),PRIOR|{NEW})==existing_digests,'Existing secret metadata changed; reconcile')
if __name__=='__main__':main()
