"""One isolated source acceptance; bounded API budget, no publishing."""
import contextlib,datetime,json,os,signal,tempfile
from pathlib import Path
from pipeline import Pipeline,require
from pipeline_runner import Runner
from pipeline_intake import source_manifest
from pipeline_notation import dependency
from gpt_provider import OpenAIProvider
from paid_trial_key import decode_key
from stage_services import parse
from review_client import Relay,sync_worker
from worker import exclusive
CAP=2_000_000

def summarize(p,j):
    r=p.db.execute('SELECT COUNT(*),COALESCE(SUM(actual_micros),0),COALESCE(SUM(COALESCE(actual_micros,maximum_micros)),0),COALESCE(SUM(actual_micros IS NULL),0) FROM api_reservation').fetchone()
    require(r[2]<=CAP,'Trial cap exceeded; stop')
    reviews={x['stage']:x['id'] for x in p.db.execute("SELECT id,stage FROM review_outbox WHERE job=? AND status='delivered'",(j,))}
    return {'states':{s:p.stage(j,s)['state'] for s in ('source','rights','layout','transcribe','verify')},'calls':r[0],'actual_micros':r[1],'reserved_micros':r[2],'unsettled':r[3],'reviews':reviews}

def tick(root,p,relay,cfg,key,*,provider_cls=OpenAIProvider):
    rows=p.db.execute('SELECT id FROM pipeline_jobs').fetchall();require(len(rows)==1,'Expected isolated single-source trial');j=rows[0]['id'];_,m=source_manifest(p,j)
    require(p.stage(j,'source')['state']=='done','Source gate incomplete')
    sync_worker(p,relay,cfg['dot_review_public_pem'].encode(),key)
    runner=Runner(p,root)
    if p.stage(j,'rights')['state']=='pending':runner.run_one({'rights'})
    p.require_paid_rights(j)
    r=dependency(p,j,'rights');require(r['distribution_permission'] is False,'Private trial cannot authorize publication')
    # One isolated source, no increase or reset across boots.
    month=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m');require(month=='2027-01','Trial authorization expired')
    row=p.db.execute('SELECT monthly_micros,default_score_micros FROM api_budget WHERE month=?',(month,)).fetchone()
    require(row is None or tuple(row)==(CAP,CAP),'Existing budget differs')
    if row is None:p.set_budget(month,CAP,CAP)
    def provider(p,c):
        require(c['job']==j and c['stage'] in ('layout','transcribe'),'Wrong paid trial scope')
        api=provider_cls(allow_remote=True,budget_usd=2,max_calls=80,max_output_tokens=8192)
        api.bind_pipeline(p,c);api.start_journal(Path(tempfile.mkdtemp(prefix='provider-',dir=p.root))/'journal');return api
    runner.provider_factory=provider
    for _ in range(2):
        step=runner.run_one({'layout','transcribe'})
        if step is None or step['state']!='done':break
    if p.stage(j,'transcribe')['state']=='done' and p.stage(j,'verify')['state']=='pending':runner.run_one({'verify'})
    sync_worker(p,relay,cfg['dot_review_public_pem'].encode(),key)
    return summarize(p,j)

def main():
    os.umask(0o077);signal.alarm(3600);root=Path('/data')
    require(os.getuid()==0 and os.path.ismount(root) and not root.is_symlink(),'Expected exact private volume')
    require(not any(os.environ.get(k) for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','UEBEN_PUBLISH_SECRET','UEBEN_REVISION_SECRET','FLY_API_TOKEN','GITHUB_TOKEN')),'Unexpected credentials')
    cfg=parse(os.environ.get('UEBEN_STAGE_SERVICES',''));nonce=os.environ.get('UEBEN_TEST_RUN_NONCE','')
    key=root/'review-worker-private'/'history-bootstrap-private.pem';cipher=Path('/run/ueben-paid-trial-key.enc')
    require(key.is_file() and not key.is_symlink() and key.stat().st_mode&0o077==0 and cipher.is_file() and not cipher.is_symlink(),'Missing trial key evidence')
    raw=key.read_bytes();api_key=decode_key(cipher.read_bytes(),nonce,raw);cipher.unlink()
    os.chown(root,10001,10001);os.chmod(root,0o700);os.setgroups([]);os.setgid(10001);os.setuid(10001)
    os.environ['OPENAI_API_KEY']=api_key;del api_key
    with exclusive(root/'pipeline-controller.lock'),contextlib.closing(Pipeline(root/'novel-source-acceptance'/'ledger')) as p:
        relay=Relay(cfg['origin'],cfg['review_worker'],platform_token=cfg['sites_dispatch'])
        result=tick(root,p,relay,cfg,raw)
    os.environ.pop('OPENAI_API_KEY',None)
    print('PAID_TRIAL_RESULT:'+nonce,json.dumps(result,sort_keys=True),flush=True)
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('PAID_TRIAL_FAILED:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'),type(exc).__name__,flush=True)
        raise SystemExit(1) from None
