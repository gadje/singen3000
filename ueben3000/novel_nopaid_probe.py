"""Private novel-score continuation with no model or Drive credentials.

Adopts only the previously admitted isolated score and exact retained budget
ledger. A manual source correction can finish transcription, then independent
verification, compile, display, native render, audio QA and private package.
No production publication; optional private preview only after UI acceptance.
"""
import contextlib,hashlib,json,os,re,shutil,signal,sqlite3
from pathlib import Path
from collections import Counter
from pipeline import Pipeline,require,digest
from pipeline_notation import dependency
from pipeline_runner import Runner
from pipeline_native import compiled
from preview_client import PreviewClient
from preview_browser import probe
from review_client import Relay
from stage_executor import tick
from stage_services import parse,ORIGIN
from worker import exclusive
from paid_trial_probe import CAP, summarize

STAGES=('source','rights','layout','transcribe','verify','compile','display','render','audio_qa','package','stage_player','publish','live_verify')
def native_snapshot(root,source):
    """Read-only snapshot of all native rows; only exact trial row may change."""
    path=root/'queue.sqlite3'
    require(path.is_file() and not path.is_symlink(),'Existing native queue missing')
    with contextlib.closing(sqlite3.connect(path.resolve().as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        rows=[]
        for r in db.execute('SELECT * FROM jobs ORDER BY id'):
            value={k:hashlib.sha256(r[k]).hexdigest() if isinstance(r[k],bytes) else r[k] for k in r.keys()}
            rows.append(value)
    return {r['id']:digest(r) for r in rows if r['source_sha']!=source},[r['id'] for r in rows if r['source_sha']==source]

def budget_snapshot(p):
    rows=[tuple(r) for r in p.db.execute('SELECT * FROM api_reservation ORDER BY request_key')]
    caps=[tuple(r) for r in p.db.execute('SELECT * FROM api_budget ORDER BY month')]
    return digest([rows,caps])

QA_COUNT_KEYS=('stems','notes','sustained_silent','sustained_pitch_or_periodicity','short_checked','short_flags','rest_noise_samples','connection_flags','peak_failures')

def qa_counts(p,j):
    """Only aggregate technical counts from exact held evidence; never export
    pitches, note indices, title, source text, audio bytes, or credentials."""
    if p.stage(j,'audio_qa')['state']!='held':return None
    row=p.db.execute("SELECT evidence_sha FROM review_outbox WHERE job=? AND stage='audio_qa' AND status IN ('pending','delivered')",(j,)).fetchall()
    require(len(row)==1,'Expected one exact open audio QA review')
    ev=json.loads(p.artifact(row[0]['evidence_sha']).read_text())
    require(ev['job']==j and ev['stage']=='audio_qa' and ev['input_sha']==p.stage(j,'audio_qa')['input_sha'],'QA evidence scope changed')
    # The evidence contains quality JSON, clip index and PCM clips. Inspect
    # only JSON objects; do not materialize or log any audio.
    candidates=[]
    for h in ev['artifacts']:
        f=p.artifact(h)
        with f.open('rb') as stream:prefix=stream.read(1)
        if prefix==b'{':
            v=json.loads(f.read_text())
            if v.get('format')=='ueben-pcm-qa-1':candidates.append(v)
    require(len(candidates)==1,'Exact QA measurement artifact missing')
    q=candidates[0];c,_=compiled(p,j)
    require(q['source_sha']==c['source_sha'] and q['candidate']['native_job_id']==c['native_job_id'],'QA candidate changed')
    rows=q['checks'];out={k:0 for k in QA_COUNT_KEYS};out['stems']=len(rows)
    for r in rows:
        out['notes']+=r['notes'];out['short_checked']+=r['short_checked'];out['short_flags']+=len(r['short_flags']);out['rest_noise_samples']+=r['rest_noise_samples'];out['connection_flags']+=len(r['connection_flags']);out['peak_failures']+=int(r['peak']>.90)
        for f in r['sustained_flags']:
            require(f['reason'] in ('silent','pitch-or-periodicity'),'Unknown sustained failure')
            out['sustained_silent' if f['reason']=='silent' else 'sustained_pitch_or_periodicity']+=1
    require(all(type(v) is int and v>=0 for v in out.values()),'Invalid QA aggregate')
    return out

def run_trial(root,p,relay,cfg,key,*,enable_preview=False,context_repair=False):
    require(type(enable_preview) is bool and type(context_repair) is bool,'Explicit isolated options required')
    rows=p.db.execute('SELECT id,source_sha FROM pipeline_jobs').fetchall()
    require(len(rows)==1,'Expected single isolated novel score')
    j,source=tuple(rows[0]);require(all(p.stage(j,s)['state']=='done' for s in ('source','rights','layout')),'Verified source, rights or layout missing')
    rights=dependency(p,j,'rights');require(rights['source_sha']==source and rights['private_render_permission'] is True and rights['distribution_permission'] is False,'Private rights gate differs')
    prior=summarize(p,j);require(prior['unsettled']==0 and prior['reserved_micros']<=CAP,'Unresolved API budget')
    budget=budget_snapshot(p);other,trial=native_snapshot(root,source)
    if p.stage(j,'compile')['state']=='done':
        c,job=compiled(p,j);require(set(trial)<={c['native_job_id']},'Different active native job for novel source')
    else:
        require(not trial,'Unexpected native job before exact compilation')
    if enable_preview:
        require(cfg['origin']==ORIGIN and os.environ.get('UEBEN_PREVIEW_ORIGIN',ORIGIN)==ORIGIN,'Unexpected private preview origin')
        os.environ['UEBEN_PREVIEW_ORIGIN']=ORIGIN
    preview=PreviewClient(cfg['origin'],cfg['preview_write'],cfg['preview_read'],platform_token=cfg['sites_dispatch']) if enable_preview else None
    runner=Runner(p,root,preview_client=preview,playback_probe=probe if enable_preview else None)
    # No provider factory installed; exact original paid passes read locally.
    try:
        counts=Counter()
        if context_repair and p.stage(j,'audio_qa')['state']=='held':
            # Reconcile a prepared local context attempt before any relay sync
            # could consume a competing correction against its old candidate.
            require(all(p.stage(j,s)['state']=='done' for s in ('transcribe','verify','compile','display','render')),'Context repair requires fully verified existing render')
        else:counts.update(tick(p,runner,relay,cfg['dot_review_public_pem'].encode(),key,limit=8,stages={'transcribe','verify','compile','display'}))
        # Verify exact compiled size before touching render or package. Low
        # storage must not block source verification or consume a render.
        if all(p.stage(j,s)['state']=='done' for s in ('compile','display')):
            c,job=compiled(p,j)
            pcm=job['frames_total']*job['hop_size']*2*len(job['parts'])
            if p.stage(j,'package')['state']!='done' and shutil.disk_usage(root).free<max(512*1024*1024,3*pcm+256*1024*1024):counts['capacity_pending']+=1
            else:
                repair_status=None
                if context_repair and p.stage(j,'audio_qa')['state']=='held':
                    from held_context_repair import attempt
                    repair_status=attempt(p,j,root,relay);counts['context_'+repair_status]+=1
                if repair_status!='transport_pending':counts.update(tick(p,runner,relay,cfg['dot_review_public_pem'].encode(),key,limit=8,stages={'render','audio_qa','package','stage_player'}))
        counts=dict(counts)
    finally:
        require(budget_snapshot(p)==budget,'Paid ledger or cap changed in no-paid continuation')
        after,trial=native_snapshot(root,source);require(after==other,'Unrelated native queue changed')
        if p.stage(j,'compile')['state']=='done':
            c,_=compiled(p,j);require(set(trial)<={c['native_job_id']},'Unrelated trial native job appeared')
        else:require(not trial,'Unexpected native job without compilation')
        require(p.stage(j,'publish')['state']=='pending' and p.stage(j,'live_verify')['state']=='pending','Unexpected publication state')
    summary=summarize(p,j)
    reviews={r['stage']:r['id'] for r in p.db.execute("SELECT id,stage FROM review_outbox WHERE job=? AND status='delivered'",(j,))}
    return {'states':{s:p.stage(j,s)['state'] for s in STAGES},'actual_micros':summary['actual_micros'],'reserved_micros':summary['reserved_micros'],'calls':summary['calls'],'unsettled':summary['unsettled'],'reviews':reviews,'counts':counts,'native_queue_unchanged':True,'preview_enabled':enable_preview,'qa_counts':qa_counts(p,j)}

def main():
    os.umask(0o077);signal.alarm(3600);root=Path('/data')
    require(os.getuid()==0 and os.path.ismount(root) and not root.is_symlink(),'Expected exact private volume')
    require(not any(os.environ.get(k) for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','UEBEN_PUBLISH_SECRET','UEBEN_REVISION_SECRET','GOOGLE_APPLICATION_CREDENTIALS','FLY_API_TOKEN','GITHUB_TOKEN')),'Unexpected non-staging credentials')
    # Stable app secrets are unchanged; remove unrelated values from this
    # particular process. They are never used by the continuation.
    for k in ('UEBEN_DRIVE_CONFIG','UEBEN_DRIVE_SERVICE_ACCOUNT'):os.environ.pop(k,None)
    cfg=parse(os.environ.get('UEBEN_STAGE_SERVICES',''));nonce=os.environ.get('UEBEN_TEST_RUN_NONCE','');flag=os.environ.get('UEBEN_TRIAL_ENABLE_PREVIEW','0');repair_flag=os.environ.get('UEBEN_TRIAL_CONTEXT_REPAIR','0')
    require(re.fullmatch('[a-f0-9]{32}',nonce) is not None and flag in ('0','1') and repair_flag in ('0','1'),'Invalid isolated run scope')
    key=root/'review-worker-private'/'history-bootstrap-private.pem'
    require(key.is_file() and not key.is_symlink() and key.stat().st_mode&0o077==0,'Persistent review recipient missing')
    raw=key.read_bytes();require(raw.startswith(b'-----BEGIN PRIVATE KEY-----'),'Unexpected private key')
    os.chown(root,10001,10001);os.chmod(root,0o700);os.setgroups([]);os.setgid(10001);os.setuid(10001)
    with exclusive(root/'pipeline-controller.lock'),contextlib.closing(Pipeline(root/'novel-source-acceptance'/'ledger')) as p:
        relay=Relay(cfg['origin'],cfg['review_worker'],platform_token=cfg['sites_dispatch'])
        result=run_trial(root,p,relay,cfg,raw,enable_preview=flag=='1',context_repair=repair_flag=='1')
    print('NOVEL_NOPAID_RESULT:'+nonce,json.dumps(result,sort_keys=True),flush=True)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('NOVEL_NOPAID_FAILED:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'),type(exc).__name__,flush=True)
        raise SystemExit(1) from None
