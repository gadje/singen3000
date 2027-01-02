"""Read-only new PCM gates against the exact retained repaired actual candidate."""
import contextlib,os,json,signal,time,sqlite3
from pathlib import Path
from worker import exclusive,check_output
from job_format import require_native,job_id,note_grid
from pipeline_pcm import pcm_check
from runtime.native_integrity import verify

ROOT=Path('/data')
EXPECTED='8f59700feae78d2fe4470bed40911abed9e45e22d8fc95604d54b749c92254b6'
def need(ok,msg):
    if not ok:raise RuntimeError(msg)
def boot():
    os.umask(0o077);signal.alarm(300)
    need(os.getuid()==0 and os.path.ismount(ROOT) and not ROOT.is_symlink(),'Expected private staging volume')
    os.chown(ROOT,10001,10001);os.chmod(ROOT,0o700);os.setgroups([]);os.setgid(10001);os.setuid(10001)
    need(not any(os.environ.get(k) for k in ('FLY_API_TOKEN','OPENAI_API_KEY','ANTHROPIC_API_KEY','GITHUB_TOKEN','GOOGLE_APPLICATION_CREDENTIALS')),'Unexpected credentials')
    with exclusive(ROOT/'install.lock'),exclusive(ROOT/'worker.lock'),exclusive(ROOT/'runtime'/'queue.lock'),contextlib.closing(sqlite3.connect((ROOT/'queue.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row
        rows=db.execute('SELECT * FROM jobs').fetchall();need(len(rows)==1 and rows[0]['state']=='Needs review' and rows[0]['id']==EXPECTED and rows[0]['attempt']==1,'Unexpected retained queue')
        row=rows[0];job=require_native(json.loads(row['payload']));need(job_id(job)==EXPECTED and len(job['parts'])==8 and sum(len(note_grid(p)) for p in job['parts'])==932,'Wrong job')
        output=(ROOT/row['output']).resolve(strict=True);need(output.is_relative_to(ROOT/'outputs'),'Unsafe output')
        report=check_output(output,job,EXPECTED);need(report['native_model_fingerprints']==verify(ROOT/'runtime'),'Runtime fingerprint mismatch')
        result=pcm_check(output,job,report)
        final=db.execute('SELECT * FROM jobs').fetchall();need([tuple(x) for x in final]==[tuple(x) for x in rows],'Queue unexpectedly changed')
        need(report==check_output(output,job,EXPECTED),'Retained candidate changed')
    totals=[sum(len(x['sustained_flags']) for x in result),sum(x['short_checked'] for x in result),sum(len(x['short_flags']) for x in result),sum(x['rest_noise_samples'] for x in result),sum(len(x['connection_flags']) for x in result),sum(x['peak']>.90 for x in result)]
    print('PIPELINE_PCM_ACTUAL_COMPLETE: 8 stems; 932 notes; sustained flags %d; short checked %d; short flags %d; rest noise samples %d; connection flags %d; peak failures %d; candidate unchanged.'%tuple(totals),flush=True)
    time.sleep(120)
if __name__=='__main__':
    try:boot()
    except Exception as e:
        print('PIPELINE_PCM_ACTUAL_FAILED:',type(e).__name__,flush=True)
        raise SystemExit(1) from None
