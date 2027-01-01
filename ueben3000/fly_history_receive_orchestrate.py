"""Import reviewed history into private staging, verify metadata, restore image."""
import os,re,subprocess,time
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
IMPORT=re.compile(r'HISTORY_IMPORT_VERIFIED: ([a-f0-9]{64})')
REFRESH=re.compile(r'DRIVE_METADATA_REFRESH_VERIFIED: (\d+) folders; (\d+) PDF records; no score download or job launch')
def main():
 image=os.environ.get('STAGING_IMAGE','');need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected staging image')
 need(api('GET').get('name')==APP,'Wrong app');ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
 need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources');v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
 m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped code-only staging machine')
 # The stable stage credentials must already be deployed via Fly's secret
 # store by the explicitly approved provisioning workflow, never config.env.
 try:
  api('POST','/machines/'+MID,{'config':{**prior,'image':image,'files':[]},'skip_launch':True});staged=wait_state({'stopped','created'},180);need((staged.get('image_ref')or{}).get('digest')==image.split('@')[1],'Unexpected overlay image')
  api('POST','/machines/'+MID+'/start');deadline=time.monotonic()+240;verified=False
  while time.monotonic()<deadline:
   m=machine();verify(m);res=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
   if res.returncode==0:
    a=IMPORT.findall(res.stdout);b=REFRESH.findall(res.stdout)
    if a and b:
     need(0<int(b[-1][0])<=100 and int(b[-1][1])<=3000,'Invalid metadata summary');print('HISTORY_IMPORT_VERIFIED:',a[-1],flush=True);print('DRIVE_METADATA_REFRESH_VERIFIED:',b[-1][0],'folders;',b[-1][1],'PDF records; no score download or job launch',flush=True);verified=True;break
   need(m.get('state')!='stopped','Guest stopped before history confirmation');time.sleep(10)
  need(verified,'No bounded history/metadata confirmation')
 finally:
  current=machine();verify(current)
  if current.get('state') not in ('stopped','created'):
   subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);wait_state({'stopped'},90)
  api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True});clean=wait_state({'stopped','created'},180);need(not verify(clean).get('files') and (clean.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Original staging configuration not restored');print('STAGING_RESTORED: stopped; code-only image and volume retained.',flush=True)
if __name__=='__main__':main()
