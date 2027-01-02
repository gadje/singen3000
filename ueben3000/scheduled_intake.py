"""Bounded acquisition adapter for existing authorized Drive metadata.

Not a live scheduler entry point. Caller holds the durable controller lock;
metadata refresh is separate and must use the proved read-only owner mapping.
Default is a read-only plan, explicit acquisition never authorizes rendering,
remote model spend, or publication. Existing source stages enforce rights.
"""
import json,time,sqlite3
from pipeline import require,ishash
from drive_intake import config
from drive_authorized_inventory import mapped_permissions
from drive_source import acquire

PENDING='Pending content verification'


def schema(db):
    db.execute('''CREATE TABLE IF NOT EXISTS drive_acquisition_attempts(file_id TEXT NOT NULL,profile_sha TEXT NOT NULL,status TEXT NOT NULL,started REAL NOT NULL,job_id TEXT,source_sha TEXT,PRIMARY KEY(file_id,profile_sha))''')


def available_slots(p,*,current=None):
    """Reserve capacity for existing unadmitted jobs, including priority refreshes.
    Runner independently fences actual distinct-source admission every five hours.
    """
    current=time.time() if current is None else current
    admitted=p.db.execute('SELECT COUNT(DISTINCT source_sha) FROM pipeline_admissions WHERE admitted>?',(current-5*3600,)).fetchone()[0]
    waiting=p.db.execute('''SELECT COUNT(DISTINCT j.source_sha) FROM pipeline_jobs j WHERE NOT EXISTS(SELECT 1 FROM pipeline_admissions a WHERE a.job=j.id) AND EXISTS(SELECT 1 FROM pipeline_stage s WHERE s.job=j.id AND s.state!='done')''').fetchone()[0]
    return max(0,2-admitted-waiting)


def _already_admitted(p,file_id,profile_sha):
    matches=set()
    for r in p.db.execute('SELECT j.id,j.source_sha,i.intake_sha FROM pipeline_jobs j JOIN pipeline_intakes i ON i.job=j.id WHERE j.profile_sha=?',(profile_sha,)):
        m=json.loads(p.artifact(r['intake_sha']).read_text())
        require(m['source_sha']==r['source_sha'],'Intake history mismatch')
        if m['origin']['provider']=='drive' and m['origin']['locator']==file_id:matches.add((r['id'],r['source_sha']))
    require(len(matches)<=1,'Conflicting exact edition records need source review')
    return next(iter(matches),None)


def _settle(db,file_id,profile_sha,job,source):
    require(ishash(job) and ishash(source),'Invalid durable acquisition receipt')
    with db:
        r=db.execute('SELECT score_sha256 FROM drive_candidates WHERE file_id=?',(file_id,)).fetchone();require(r is not None and r[0] in (None,source),'Current candidate differs')
        db.execute('UPDATE drive_candidates SET score_sha256=? WHERE file_id=?',(source,file_id))
        db.execute('UPDATE drive_processing SET state=?,source_sha256=?,updated=? WHERE file_id=?',('Admitted',source,time.time(),file_id))
        db.execute("UPDATE drive_acquisition_attempts SET status='admitted',job_id=?,source_sha=? WHERE file_id=? AND profile_sha=?",(job,source,file_id,profile_sha))


def _reconcile_started(p,db,profile_sha):
    recovered=0;held=0
    for r in db.execute("SELECT file_id FROM drive_acquisition_attempts WHERE profile_sha=? AND status='started' ORDER BY started",(profile_sha,)).fetchall():
        file=r[0];prior=_already_admitted(p,file,profile_sha)
        if prior:_settle(db,file,profile_sha,*prior);recovered+=1
        else:
            # No proof of completed acquisition: preserve the attempt instead
            # of automatic repeated downloads / ambiguous source revisions.
            with db:
                db.execute("UPDATE drive_acquisition_attempts SET status='held' WHERE file_id=? AND profile_sha=?",(file,profile_sha))
                db.execute('UPDATE drive_processing SET state=?,review_note=?,updated=? WHERE file_id=?',('Needs acquisition review','Interrupted acquisition; reconcile exact source before retry',time.time(),file))
            held+=1
    return recovered,held


def selection(p,db,profile_sha,*,limit=2):
    require(ishash(profile_sha) and type(limit) is int and 0<=limit<=2,'Invalid bounded intake scope')
    slots=min(available_slots(p),limit);require(db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='drive_candidates'").fetchone(),'Metadata queue missing')
    # Publication history held/excluded candidates are never widened here.
    sql='''SELECT c.file_id FROM drive_candidates c JOIN drive_processing q ON q.file_id=c.file_id WHERE c.active=1 AND c.classification LIKE 'provisional eligible:%' AND q.state=? AND c.score_sha256 IS NULL'''
    has_attempts=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='drive_acquisition_attempts'").fetchone()
    if has_attempts:
        sql+=' AND NOT EXISTS(SELECT 1 FROM drive_acquisition_attempts a WHERE a.file_id=c.file_id AND a.profile_sha=?)';args=(PENDING,profile_sha,slots)
    else:args=(PENDING,slots)
    rows=db.execute(sql+' ORDER BY c.first_seen,c.file_id LIMIT ?',args).fetchall()
    return [r[0] for r in rows]


def tick(p,db,raw_config,reader,profile_sha,*,allow_acquire=False,limit=2):
    """Return aggregate status only. No metadata or file content in logs."""
    require(type(allow_acquire) is bool,'Explicit source acquisition flag required');cfg=config(raw_config);require(mapped_permissions(db,cfg) is not None,'Official owner mapping must be proven first')
    if not allow_acquire:return {'planned':len(selection(p,db,profile_sha,limit=limit)),'acquired':0,'recovered':0,'held':0,'mode':'read_only_plan'}
    schema(db);recovered,held=_reconcile_started(p,db,profile_sha);taken=0
    chosen=selection(p,db,profile_sha,limit=limit)
    for ident in chosen:
        prior=_already_admitted(p,ident,profile_sha)
        with db:db.execute("INSERT INTO drive_acquisition_attempts VALUES(?,?, 'started',?,NULL,NULL)",(ident,profile_sha,time.time()))
        if prior:_settle(db,ident,profile_sha,*prior);recovered+=1;continue
        try:
            j,_=acquire(p,db,raw_config,reader,ident,profile_sha,authorized_source=True)
            row=p.db.execute('SELECT source_sha FROM pipeline_jobs WHERE id=?',(j,)).fetchone();require(row is not None,'Missing acquired source job');_settle(db,ident,profile_sha,j,row[0]);taken+=1
        except Exception as exc:
            # Leave any exact durable intake that committed during an interrupted
            # call recoverable on the next tick. Do not retry/download in a loop.
            prior=_already_admitted(p,ident,profile_sha)
            if prior:_settle(db,ident,profile_sha,*prior);recovered+=1
            else:
                with db:
                    db.execute("UPDATE drive_acquisition_attempts SET status='held' WHERE file_id=? AND profile_sha=?",(ident,profile_sha))
                    db.execute('UPDATE drive_processing SET state=?,review_note=?,updated=? WHERE file_id=?',('Needs acquisition review',type(exc).__name__,time.time(),ident))
                held+=1
    return {'planned':len(chosen),'acquired':taken,'recovered':recovered,'held':held,'mode':'explicit_private_acquisition'}
