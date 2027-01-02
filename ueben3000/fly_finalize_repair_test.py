"""One private repair acceptance of the already-rendered review candidate."""
import contextlib,hashlib,json,os,signal,time,sqlite3
from pathlib import Path
from worker import connect,exclusive,repair,check_output
from job_format import require_native,job_id,note_grid
from real_score_review import export

ROOT=Path('/data')
EXPECTED='8f59700feae78d2fe4470bed40911abed9e45e22d8fc95604d54b749c92254b6'
ORIGINAL_CIPHERTEXT='bb4267147b56c3366b3da26a1c8968ed59572c121dfb66946781c08011b0e7c4'
UID=GID=10001

def need(ok,msg):
    if not ok:raise RuntimeError(msg)

def boot():
    os.umask(0o077);signal.alarm(3250)
    need(os.getuid()==0 and os.path.ismount(ROOT) and not ROOT.is_symlink(),'Missing existing staging volume')
    os.chown(ROOT,UID,GID);os.chmod(ROOT,0o700);os.setgroups([]);os.setgid(GID);os.setuid(UID)
    need(os.geteuid()==UID and os.getegid()==GID,'Could not drop privileges')
    need(not any(os.environ.get(k) for k in ('FLY_API_TOKEN','OPENAI_API_KEY','ANTHROPIC_API_KEY','GITHUB_TOKEN','GOOGLE_APPLICATION_CREDENTIALS')),'Unexpected service credentials')
    need((ROOT/'runtime/models').is_dir() and (ROOT/'archives').is_dir(),'Existing verified archives required')
    need((ROOT/'queue.sqlite3').is_file() and not (ROOT/'queue.sqlite3').is_symlink(),'Expected existing private staging queue')
    need(os.statvfs(ROOT).f_bavail*os.statvfs(ROOT).f_frsize>=512*1024*1024,'Not enough existing volume space')
    out=ROOT/'native-repair-final-review.enc';need(not out.exists(),'Existing repaired export; do not overwrite or duplicate')
    prior=ROOT/'native-repair-review.enc'
    with prior.open('rb') as f:need(hashlib.file_digest(f,'sha256').hexdigest()==ORIGINAL_CIPHERTEXT,'Wrong retained pre-repair export')
    with exclusive(ROOT/'install.lock'):
        t=time.monotonic()
        with contextlib.closing(connect(ROOT)) as db:
            rows=db.execute('SELECT * FROM jobs').fetchall()
            need(len(rows)==1 and rows[0]['state']=='Needs review' and rows[0]['id']==EXPECTED and rows[0]['attempt']==1,'Unexpected review state')
            row=rows[0];job=require_native(json.loads(row['payload']))
            need(job_id(job)==EXPECTED and len(job['parts'])==8 and sum(len(note_grid(p)) for p in job['parts'])==932,'Unexpected retained verified job')
            source=(ROOT/row['output']).resolve()
            original=check_output(source,job,EXPECTED,allow_review_flags=True)
            need(sum(len(p['sustained_flags']) for p in original['parts'])==1,'Unexpected initial review flags')
            before,after=repair(ROOT,db,EXPECTED)
            need(before==1 and after==0,'Targeted repair did not strictly improve; original retained')
            new=db.execute('SELECT * FROM jobs WHERE id=?',(EXPECTED,)).fetchone()
            need(new['state']=='Needs review' and new['attempt']==1 and new['output']!=row['output'],'Repair changed state or re-rendered whole job')
            directory=(ROOT/new['output']).resolve()
            report=check_output(directory,job,EXPECTED,allow_review_flags=True)
            preserved=check_output(source,job,EXPECTED,allow_review_flags=True)
            need(preserved==original,'Original candidate changed')
            need(sum(len(p['sustained_flags']) for p in report['parts'])==after,'Repair report differs from actual flags')
            for p,q in zip(original['parts'],report['parts']):
                need({f['note_index'] for f in q['sustained_flags']}<={f['note_index'] for f in p['sustained_flags']},'New review flags')
                print(f"REPAIR_PART: {p['part']}; {len(p['sustained_flags'])} -> {len(q['sustained_flags'])} flags",flush=True)
            if after:
                try:check_output(directory,job,EXPECTED)
                except ValueError as exc:need('Unresolved sustained-note review flags' in str(exc),'Unexpected strict gate failure')
                else:raise RuntimeError('Flagged candidate passed strict gate')
            else:check_output(directory,job,EXPECTED)
            digest=export(directory,report,Path('/app/real_score_review_public.pem'),out)
        with contextlib.closing(sqlite3.connect((ROOT/'queue.sqlite3').as_uri()+'?mode=ro',uri=True)) as db:
            need(db.execute('SELECT id,state,attempt FROM jobs').fetchall()==[(EXPECTED,'Needs review',1)],'Persistent queue review state mismatch')
    print(f'FINAL_REPAIR_REVIEW_READY: 8 stems; 932 notes covered; {before} -> {after} flags; {time.monotonic()-t:.1f}s; encrypted export {out.stat().st_size} bytes SHA256 {digest}; one Needs review row; not approved or published.',flush=True)
    signal.signal(signal.SIGTERM,lambda *_:raise_stop())
    time.sleep(210)

def raise_stop():raise SystemExit(0)

if __name__=='__main__':
    try:boot()
    except Exception as exc:
        print('FINAL_REPAIR_TEST_FAILED:',type(exc).__name__,flush=True)
        raise SystemExit(1) from None

