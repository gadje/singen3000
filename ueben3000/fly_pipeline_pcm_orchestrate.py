"""Verify retained audio read-only on the isolated existing Fly application."""
import os,re,subprocess,time
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
MARKER=re.compile(r'PIPELINE_PCM_ACTUAL_COMPLETE: 8 stems; 932 notes; sustained flags \d+; short checked \d+; short flags \d+; rest noise samples \d+; connection flags \d+; peak failures \d+; candidate unchanged\.')
def main():
 image=os.environ.get('STAGING_IMAGE','');need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected staging image')
 need(api('GET').get('name')==APP,'Wrong app')
 ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
 need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources')
 v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
 m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped original staging machine')
 try:
  api('POST','/machines/'+MID,{'config':{**prior,'image':image,'files':[]},'skip_launch':True});staged=wait_state({'stopped','created'},180);need((staged.get('image_ref')or{}).get('digest')==image.split('@')[1],'Wrong staging image')
  api('POST','/machines/'+MID+'/start');deadline=time.monotonic()+300
  while time.monotonic()<deadline:
   m=machine();verify(m)
   logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
   if logs.returncode==0:
    found=MARKER.findall(logs.stdout)
    if found:print(found[-1],flush=True);break
    if 'PIPELINE_PCM_ACTUAL_FAILED:' in logs.stdout:raise RuntimeError('Actual retained PCM read-only check failed')
   need(m.get('state')!='stopped','Guest stopped before quality result');time.sleep(8)
  else:raise RuntimeError('No quality result')
 finally:
  current=machine();verify(current)
  if current.get('state') not in ('stopped','created'):
   subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);wait_state({'stopped'},90)
  api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True});clean=wait_state({'stopped','created'},180)
  need(not verify(clean).get('files') and (clean.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Original staging image not restored')
  print('STAGING_RESTORED: stopped; code-only image and retained score unchanged.',flush=True)
if __name__=='__main__':main()
