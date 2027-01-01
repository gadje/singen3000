"""Bounded private Fly worker, after explicit stage-service provisioning.

Runs the real fenced ledger, encrypted review relay and private preview;
deliberately lacks provider, Drive acquisition and publication credentials.
No automatic paid calls or production cutover. Each invocation is bounded;
unexpected stages stay held/reconcile rather than being silently re-run.
"""
import contextlib,os,signal,json
from collections import Counter
from pathlib import Path
from pipeline import Pipeline,require
from pipeline_runner import Runner
from preview_client import PreviewClient
from preview_browser import probe
from review_client import Relay,sync_worker
from stage_services import parse,ORIGIN
from worker import exclusive

STAGES={'source','rights','layout','transcribe','verify','compile','display','render','audio_qa','package','stage_player'}
def tick(p,runner,relay,dot_public,worker_private,*,limit=16,stages=None):
    stages=STAGES if stages is None else set(stages);require(stages<=STAGES,'Unexpected stage scope')
    require(type(limit) is int and 1<=limit<=32,'Bounded stage work required')
    result=Counter();p.expire()
    def sync():
        try:
            r=sync_worker(p,relay,dot_public,worker_private)
            result.update({'reviews_offered':r['offered'],'corrections_consumed':r['consumed']})
        except Exception as e:
            # Relay transport may be transient; independent local stages can
            # progress, but keep the exact private review journal intact.
            result['review_transport_pending']+=1
    sync()
    # Actual native/preview reconciliation adopts exact completed outputs,
    # never guesses that an expired lease means the old operation failed.
    rows=p.db.execute("SELECT job,stage FROM pipeline_stage WHERE state='reconcile' AND stage IN ('render','stage_player') ORDER BY job,stage LIMIT ?",(min(4,max(1,limit//4)),)).fetchall()
    rows=[row for row in rows if row['stage'] in stages]
    for row in rows:
        try:
            if row['stage']=='render':runner.reconcile_render(row['job'])
            else:runner.reconcile_publication(row['job'],'stage_player')
            result['reconciled']+=1
        except Exception:result['reconciliation_pending']+=1
    for _ in range(limit-len(rows)):
        step=runner.run_one(stages)
        if step is None:break
        result[step['state']]+=1
    sync()
    return dict(result)

def run(root,raw,*,limit=16):
    root=Path(root);require(root.is_dir() and not root.is_symlink(),'Expected private volume')
    cfg=parse(raw)
    require(not any(os.environ.get(k) for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','UEBEN_PUBLISH_SECRET','UEBEN_REVISION_SECRET','GOOGLE_APPLICATION_CREDENTIALS','FLY_API_TOKEN','GITHUB_TOKEN')),'Unexpected non-staging credentials')
    # Key must come from the already bootstrapped private Fly volume.
    key=root/'review-worker-private'/'history-bootstrap-private.pem'
    require(key.is_file() and not key.is_symlink() and key.stat().st_mode&0o077==0,'Persistent worker review recipient missing')
    pem=key.read_bytes();require(pem.startswith(b'-----BEGIN PRIVATE KEY-----'),'Unexpected private key')
    require(os.environ.get('UEBEN_PREVIEW_ORIGIN',ORIGIN)==ORIGIN,'Unexpected preview origin')
    os.environ['UEBEN_PREVIEW_ORIGIN']=ORIGIN
    with exclusive(root/'pipeline-controller.lock'),contextlib.closing(Pipeline(root/'pipeline')) as p:
        relay=Relay(cfg['origin'],cfg['review_worker'],platform_token=cfg['sites_dispatch'])
        preview=PreviewClient(cfg['origin'],cfg['preview_write'],cfg['preview_read'],platform_token=cfg['sites_dispatch'])
        runner=Runner(p,root,preview_client=preview,playback_probe=probe)
        return tick(p,runner,relay,cfg['dot_review_public_pem'].encode(),pem,limit=limit)

def main():
    os.umask(0o077);signal.alarm(3600)
    root=Path('/data')
    require(os.getuid()==0 and os.path.ismount(root) and not root.is_symlink(),'Expected exact private Fly mount')
    os.chown(root,10001,10001);os.chmod(root,0o700)
    os.setgroups([]);os.setgid(10001);os.setuid(10001)
    result=run(root,os.environ.get('UEBEN_STAGE_SERVICES',''))
    print('STAGE_CONTROLLER_TICK:',json.dumps(result,sort_keys=True),flush=True)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('STAGE_CONTROLLER_FAILED:',type(exc).__name__,flush=True)
        raise SystemExit(1) from None
