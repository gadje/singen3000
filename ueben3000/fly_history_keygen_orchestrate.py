"""Use existing isolated Fly application; restore original code-only image."""
import hashlib,os,re,subprocess,time
from pathlib import Path
from fly_finalize_repair_orchestrate import APP,MID,VID,OLD_IMAGE,api,machine,verify,wait_state,need
MARKER=re.compile(r'HISTORY_PUBLIC_KEY_READY: (\d+) ([a-f0-9]{64})')
def main():
 image=os.environ.get('STAGING_IMAGE','');need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected staging image')
 need(api('GET').get('name')==APP,'Wrong app')
 ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
 need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources')
 v=api('GET','/volumes/'+VID);need(v.get('encrypted') is True and v.get('size_gb')==10 and v.get('attached_machine_id')==MID,'Wrong encrypted volume')
 m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Expected stopped code-only staging machine')
 dest=Path(os.environ['RUNNER_TEMP'])/'history-bootstrap-public.pem';need(not dest.exists(),'Existing key export')
 try:
  api('POST','/machines/'+MID,{'config':{**prior,'image':image,'files':[]},'skip_launch':True});staged=wait_state({'stopped','created'},180);need((staged.get('image_ref')or{}).get('digest')==image.split('@')[1],'Unexpected overlay image')
  since=time.time();api('POST','/machines/'+MID+'/start');deadline=time.monotonic()+180;marker=None
  while time.monotonic()<deadline:
   m=machine();verify(m)
   res=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
   if res.returncode==0:
    found=MARKER.findall(res.stdout)
    if found:marker=found[-1];break
   need(m.get('state')!='stopped','Guest stopped before key export');time.sleep(8)
  need(marker is not None,'No bounded key export marker')
  size,h=marker;need(500<int(size)<2048,'Invalid public key size')
  res=subprocess.run(['flyctl','sftp','get','/data/history-bootstrap-private/history-bootstrap-public.pem',str(dest),'--machine',MID,'-a',APP,'--quiet'],capture_output=True,text=True,timeout=60)
  need(res.returncode==0 and dest.is_file() and dest.stat().st_size==int(size),'Public key export incomplete');raw=dest.read_bytes();need(raw.startswith(b'-----BEGIN PUBLIC KEY-----\n') and raw.endswith(b'-----END PUBLIC KEY-----\n') and hashlib.sha256(raw).hexdigest()==h,'Public key identity differs')
  print('HISTORY_RECIPIENT_PUBLIC_KEY_VERIFIED:',h,flush=True)
 finally:
  current=machine();verify(current)
  if current.get('state') not in ('stopped','created'):
   subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL);wait_state({'stopped'},90)
  api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True});clean=wait_state({'stopped','created'},180)
  need(not verify(clean).get('files') and (clean.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Original staging configuration not restored');print('STAGING_RESTORED: stopped; code-only image and volume retained; no score or production changes.',flush=True)
if __name__=='__main__':main()
