"""Private one-off worker acceptance orchestration. No new resources or API model calls."""
import base64
import gzip
import hashlib
import io
import json
import os
from pathlib import Path
import re
import subprocess
import time
import urllib.error
import urllib.request

APP='ueben3000-renderer'; MID='80e6299b172778'; VID='vol_v3907wmeo823lmxv'
BASE=f'https://api.machines.dev/v1/apps/{APP}'
GUEST={'cpu_kind':'performance','cpus':4,'memory_mb':8192}
OLD_IMAGE='registry.fly.io/ueben3000-renderer@sha256:ffedc6778bee7b590e1309d13118a8aa4be5c7b0922cb000479328ac36cdd23f'
EXPECTED='8f59700feae78d2fe4470bed40911abed9e45e22d8fc95604d54b749c92254b6'
MARKER=re.compile(r'REAL_SCORE_REVIEW_READY: 8 stems; 932 notes covered; (\d+) sustained checked; (\d+) sustained review flags; (\d+) review-only short notes; [\d.]+s; encrypted export (\d+) bytes SHA256 ([a-f0-9]{64}); one Needs review row; not approved or published\.')

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None

def api(method,path='',payload=None):
    token=os.environ.get('FLY_API_TOKEN','');need(token.startswith('FlyV1 '),'Missing scoped Fly token')
    raw=json.dumps(payload).encode() if payload is not None else (b'' if method=='POST' else None)
    request=urllib.request.Request(BASE+path,data=raw,method=method,headers={'Authorization':token,'Content-Type':'application/json','Accept':'application/json'})
    try:
        with urllib.request.build_opener(NoRedirect()).open(request,timeout=60) as response:
            data=response.read();return json.loads(data) if data else None
    except urllib.error.HTTPError as e:raise RuntimeError(f'Fly API {method} {path}: HTTP {e.code}') from None
    except urllib.error.URLError:raise RuntimeError(f'Fly API {method} {path}: network failure') from None

def machine():return api('GET','/machines/'+MID)

def verify(m):
    cfg=m.get('config') or {}
    need(m.get('id')==MID and m.get('region')=='fra' and not cfg.get('services') and not cfg.get('schedule') and not cfg.get('auto_destroy') and (cfg.get('restart')or{}).get('policy')=='no' and all((cfg.get('guest')or{}).get(k)==v for k,v in GUEST.items()) and len(cfg.get('mounts')or[])==1 and any(x.get('volume')==VID and x.get('path')=='/data' for x in cfg.get('mounts',[])),'Unexpected staging resources or networking')
    return cfg

def wait_state(states,seconds):
    deadline=time.monotonic()+seconds
    while time.monotonic()<deadline:
        m=machine();verify(m)
        if m.get('state') in states:return m
        time.sleep(3)
    raise RuntimeError('Staging state wait exceeded deadline')

def precheck_input():
    from job_format import require_native,job_id
    encoded=os.environ.get('UEBEN_NATIVE_TEST_JOB','').strip()
    need(0<len(encoded)<48000,'Install the one-time reviewed-job repository secret before running')
    try:
        compressed=base64.b64decode(encoded,validate=True)
        with gzip.GzipFile(fileobj=io.BytesIO(compressed)) as f:raw=f.read(2*1024*1024+1)
        need(len(raw)<2*1024*1024,'Private input exceeds bounds')
        need(job_id(require_native(json.loads(raw)))==EXPECTED,'Unexpected private input')
    except Exception:raise RuntimeError('Private job secret failed its exact reviewed-input validation') from None
    return encoded

def main():
    encoded=precheck_input();image=os.environ.get('STAGING_IMAGE','');need(re.fullmatch(r'registry\.fly\.io/ueben3000-renderer@sha256:[a-f0-9]{64}',image),'Unexpected staging image')
    need(api('GET').get('name')==APP,'Wrong app')
    ms=[x for x in api('GET','/machines') if x.get('state')!='destroyed'];vs=[x for x in api('GET','/volumes') if x.get('state') not in ('destroyed','destroying','pending_destroy','scheduling_destroy')]
    need(len(ms)==len(vs)==1 and ms[0]['id']==MID and vs[0]['id']==VID,'Unexpected app resources')
    vol=api('GET','/volumes/'+VID);need(vol.get('encrypted') is True and vol.get('size_gb')==10 and vol.get('attached_machine_id')==MID,'Wrong persistent volume')
    m=machine();prior=verify(m);need(m.get('state')=='stopped' and not prior.get('files') and (m.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Expected already verified stopped staging machine')
    # Configure the file through the app-private authenticated Machines API. Never print request or response data.
    config={**prior,'image':image,'files':[{'guest_path':'/run/ueben-reviewed-job.gz','raw_value':encoded}]}
    outfile=Path(os.environ['RUNNER_TEMP'])/'native-real-review.enc';need(not outfile.exists(),'Existing runner export')
    attempted=False
    try:
        attempted=True
        api('POST','/machines/'+MID,{'config':config,'skip_launch':True})
        staged=wait_state({'stopped','created'},180);verified=verify(staged)
        need((staged.get('image_ref')or{}).get('digest')==image.split('@')[1] and any(x.get('guest_path')=='/run/ueben-reviewed-job.gz' for x in verified.get('files',[])),'Reviewed input staging failed')
        api('POST','/machines/'+MID+'/start')
        deadline=time.monotonic()+2750; marker=None
        while time.monotonic()<deadline:
            m=machine();verify(m)
            logs=subprocess.run(['flyctl','logs','-a',APP,'--instance',MID,'--no-tail'],capture_output=True,text=True,timeout=45)
            if logs.returncode==0:
                match=MARKER.search(logs.stdout)
                if match:marker=match;break
                if 'REAL_SCORE_TEST_FAILED:' in logs.stdout:raise RuntimeError('Guest reported real-score failure; private queue log retained')
            if m.get('state')=='stopped':raise RuntimeError('Guest stopped before review-ready marker')
            time.sleep(18)
        need(marker is not None,'No bounded real-score review result')
        checked,flags,short,size,digest=marker.groups();need(int(checked)+int(short)==932 and 0<=int(flags)<=int(checked) and 0<int(size)<=240*1024*1024+4096,'Invalid review summary')
        print(marker.group(0),flush=True)
        # Only encrypted output is transferred, via the app's existing private access.
        copy=subprocess.run(['flyctl','sftp','get','/data/native-real-review.enc',str(outfile),'--machine',MID,'-a',APP,'--quiet'],capture_output=True,text=True,timeout=180)
        need(copy.returncode==0 and outfile.is_file() and outfile.stat().st_size==int(size),'Encrypted SFTP export incomplete; output retained privately on volume')
        with outfile.open('rb') as f:need(hashlib.file_digest(f,'sha256').hexdigest()==digest,'Encrypted review checksum mismatch')
        print('PRIVATE_REVIEW_TRANSFER_VERIFIED: encrypted file only; exact ciphertext hash matched.',flush=True)
    finally:
        if attempted:
            current=machine();verify(current)
            if current.get('state') not in ('stopped','created'):
                subprocess.run(['flyctl','machine','stop',MID,'-a',APP],check=True,timeout=90,stdout=subprocess.DEVNULL,stderr=subprocess.DEVNULL)
                wait_state({'stopped'},90)
            # Restore verified code-only image and remove temporary file attachment, without booting.
            api('POST','/machines/'+MID,{'config':{**prior,'image':OLD_IMAGE,'files':[]},'skip_launch':True})
            clean=wait_state({'stopped','created'},180)
            need(not verify(clean).get('files') and (clean.get('image_ref')or{}).get('digest')==OLD_IMAGE.split('@')[1],'Temporary private input removal not confirmed')
            print('FINAL_STAGING_STATE:',clean.get('state'),'; code-only configuration restored; file attachment removed; no live queue or publication.',flush=True)

if __name__=='__main__':main()
