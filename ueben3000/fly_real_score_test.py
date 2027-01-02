"""One verified-input staging rehearsal render; no API use or production release."""
import contextlib
import gzip
import json
import os
from pathlib import Path
import signal
import sqlite3
import time

from job_format import require_native, job_id, note_grid
from worker import connect, enqueue, run, check_output, exclusive
from real_score_review import export

ROOT=Path('/data')
INPUT=Path('/run/ueben-reviewed-job.gz')
UID=GID=10001
EXPECTED='8f59700feae78d2fe4470bed40911abed9e45e22d8fc95604d54b749c92254b6'


def need(ok,msg):
    if not ok:raise RuntimeError(msg)


def boot():
    os.umask(0o077);signal.alarm(3000)
    need(os.getuid()==0 and os.path.ismount(ROOT) and not ROOT.is_symlink(),'Missing existing staging volume')
    need(INPUT.is_file() and not INPUT.is_symlink() and 0<INPUT.stat().st_size<48000,'Missing bounded private input')
    with gzip.open(INPUT,'rb') as f:raw=f.read(2*1024*1024+1)
    INPUT.unlink();need(len(raw)<=2*1024*1024,'Private input too large')
    job=require_native(json.loads(raw));ident=job_id(job)
    need(ident==EXPECTED and len(job['parts'])==8 and len(job['bar_frames'])==53 and sum(len(note_grid(p)) for p in job['parts'])==932,'Wrong previously reviewed test input')
    os.chown(ROOT,UID,GID);os.chmod(ROOT,0o700);os.setgroups([]);os.setgid(GID);os.setuid(UID)
    need(os.geteuid()==UID and os.getegid()==GID,'Could not drop privileges')
    need(not any(os.environ.get(k) for k in ('FLY_API_TOKEN','OPENAI_API_KEY','ANTHROPIC_API_KEY','GITHUB_TOKEN','GOOGLE_APPLICATION_CREDENTIALS')),'Service credential unexpectedly present')
    need((ROOT/'runtime/models').is_dir() and (ROOT/'archives').is_dir(),'Existing verified archives required')
    need((ROOT/'queue.sqlite3').is_file() and not (ROOT/'queue.sqlite3').is_symlink(),'Expected existing private staging queue')
    need(os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>=512*1024*1024,'Not enough existing volume space')
    out=ROOT/'native-real-review.enc';need(not out.exists(),'Existing review output; do not overwrite or duplicate')
    with exclusive(ROOT/'install.lock'):
        t=time.monotonic()
        with contextlib.closing(connect(ROOT)) as db:
            need(db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]==0,'Staging queue must be empty; do not duplicate or touch other jobs')
            need(enqueue(db,job)==(ident,True),'Could not enqueue reviewed source')
            need(run(ROOT,db,1),'Worker failed; keep private staged job/log for diagnosis')
            row=db.execute('SELECT id,state,output,attempt FROM jobs').fetchone()
            need(row['state']=='Needs review' and row['id']==ident and row['attempt']==1,'Unexpected review state')
            directory=(ROOT/row['output']).resolve();need(directory.is_relative_to(ROOT/'outputs'),'Wrong private output directory')
            report=check_output(directory,job,ident,allow_review_flags=True)
            flags=sum(len(p['sustained_flags']) for p in report['parts']);short=sum(p['short_runs_requiring_review'] for p in report['parts']);checked=sum(p['checked_sustained_runs'] for p in report['parts'])
            need(checked+short==932,'Incomplete real-score note coverage')
            if flags:
                try:check_output(directory,job,ident)
                except ValueError as exc:need('Unresolved sustained-note review flags' in str(exc),'Unexpected strict gate failure')
                else:raise RuntimeError('Flagged candidate passed strict gate')
            else:check_output(directory,job,ident)
            digest=export(directory,report,Path('/app/real_score_review_public.pem'),out)
        # Reopen SQLite to verify persisted actual review state before transfer.
        with contextlib.closing(sqlite3.connect((ROOT/'queue.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
            need(db.execute('SELECT id,state,attempt FROM jobs').fetchall()==[(ident,'Needs review',1)],'Persistent queue review state mismatch')
    print(f'REAL_SCORE_REVIEW_READY: 8 stems; 932 notes covered; {checked} sustained checked; {flags} sustained review flags; {short} review-only short notes; {time.monotonic()-t:.1f}s; encrypted export {out.stat().st_size} bytes SHA256 {digest}; one Needs review row; not approved or published.',flush=True)
    # Bounded time for the CI runner to download encrypted review only over private SFTP.
    signal.signal(signal.SIGTERM,lambda *_:raise_stop())
    time.sleep(210)

def raise_stop():raise SystemExit(0)

if __name__=='__main__':
    # Do not expose private paths, lyrics, notes or traceback in Fly logs.
    try:boot()
    except Exception as exc:
        print('REAL_SCORE_TEST_FAILED:',type(exc).__name__,flush=True)
        raise SystemExit(1) from None
