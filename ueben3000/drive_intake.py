"""Private metadata queue. Keep immutable config separate from durable history.

No score download, transcription, or publish. Bootstrap reviewed history once
via an authorized local private file, then reuse the existing database.
"""
import argparse,contextlib,hashlib,json,os,sqlite3,time
from pathlib import Path
from collections import Counter
from drive_preview import inventory,classify,check,FILE_ID,OWNER_ID

def config(raw):
    check(isinstance(raw,str) and 0<len(raw)<4096,'Missing bounded private Drive config')
    j=json.loads(raw)
    check(isinstance(j,dict) and set(j)=={'format','folder_id','owner_ids','ownership_filter_approved'}
          and j['format']=='ueben-drive-config-1' and isinstance(j['folder_id'],str) and FILE_ID.fullmatch(j['folder_id'])
          and isinstance(j['owner_ids'],list) and j['owner_ids'] and len(j['owner_ids'])==len(set(j['owner_ids']))
          and all(isinstance(x,str) and OWNER_ID.fullmatch(x) for x in j['owner_ids'])
          and j['ownership_filter_approved'] is True,'Invalid or unapproved stable Drive config')
    return j
def fingerprint(j):return hashlib.sha256(json.dumps(j,sort_keys=True,separators=(',',':')).encode()).hexdigest()
def plan(j,history=None,fetcher=None):
    rows,n=inventory(j['folder_id']) if fetcher is None else inventory(j['folder_id'],fetcher)
    result=classify(rows,set(j['owner_ids']),history,True)
    return result,n
def connect(root):
    root.mkdir(exist_ok=True,parents=True,mode=0o700)
    path=root/'drive-metadata.sqlite3'
    check(not path.is_symlink(),'Unsafe metadata database path')
    db=sqlite3.connect(path,timeout=10)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS drive_candidates(file_id TEXT PRIMARY KEY,filename TEXT NOT NULL,parent_id TEXT NOT NULL,classification TEXT NOT NULL,active INTEGER NOT NULL,first_seen REAL NOT NULL,last_seen REAL NOT NULL,score_sha256 TEXT,content_reviewed INTEGER NOT NULL DEFAULT 0)')
    db.execute('CREATE TABLE IF NOT EXISTS drive_bootstrap(singleton INTEGER PRIMARY KEY CHECK(singleton=1),config_sha256 TEXT NOT NULL,history_json TEXT NOT NULL)')
    db.execute('CREATE TABLE IF NOT EXISTS drive_processing(file_id TEXT PRIMARY KEY,state TEXT NOT NULL,source_sha256 TEXT,review_note TEXT,updated REAL NOT NULL)')
    return db
def bootstrapped_history(db,j,seed=None):
    row=db.execute('SELECT config_sha256,history_json FROM drive_bootstrap WHERE singleton=1').fetchone()
    if row:
        check(row[0]==fingerprint(j),'Drive configuration changed; explicit queue migration required')
        check(seed is None,'Existing history must not be re-seeded')
        return json.loads(row[1])
    check(seed is not None,'Import private reviewed history once before applying metadata')
    check(isinstance(seed,dict) and set(seed)=={'archive','published_refresh'} and isinstance(seed['archive'],dict) and isinstance(seed['published_refresh'],list),'Invalid reviewed history seed')
    encoded=json.dumps(seed,separators=(',',':'),ensure_ascii=False)
    check(len(encoded.encode())<2*1024*1024,'History seed too large')
    with db:db.execute('INSERT INTO drive_bootstrap VALUES (1,?,?)',(fingerprint(j),encoded))
    return seed
def apply(db,rows):
    """Atomically refresh metadata only, preserving future content decisions."""
    now=time.time();counts=Counter()
    with db:
        db.execute('BEGIN IMMEDIATE')
        db.execute('UPDATE drive_candidates SET active=0')
        for r in rows:
            if r['mime']!='application/pdf':continue
            active=int(r['status'].startswith('provisional eligible:'))
            db.execute('''INSERT INTO drive_candidates(file_id,filename,parent_id,classification,active,first_seen,last_seen)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(file_id) DO UPDATE SET filename=excluded.filename,parent_id=excluded.parent_id,
                classification=excluded.classification,active=excluded.active,last_seen=excluded.last_seen''',
                (r['file_id'],r['filename'],r['parent_id'],r['status'],active,now,now))
            # Metadata changes never reset content, review, render or publication state.
            db.execute("INSERT OR IGNORE INTO drive_processing(file_id,state,updated) VALUES (?,'Pending content verification',?)",(r['file_id'],now))
            counts[r['status']]+=1
    return counts

def main():
    os.umask(0o077);p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--data',type=Path);p.add_argument('--seed-history',type=Path);a=p.parse_args()
    j=config(os.environ.get('UEBEN_DRIVE_CONFIG',''))
    if a.apply:
        check(a.data is not None,'Explicit private metadata queue path required')
        seed=None
        if a.seed_history:
            check(a.seed_history.is_file() and not a.seed_history.is_symlink() and a.seed_history.stat().st_size<2*1024*1024,'Invalid private history file')
            seed=json.loads(a.seed_history.read_text())
        with contextlib.closing(connect(a.data.resolve())) as db:
            history=bootstrapped_history(db,j,seed)
            rows,n=plan(j,history);counts=apply(db,rows)
    else:
        check(not a.seed_history,'Seed is used only during explicit one-time private bootstrap')
        rows,n=plan(j);counts=Counter(r['status'] for r in rows if r['mime']=='application/pdf')
    print(json.dumps({'folders':n,'pdf_counts':dict(counts),'mode':'metadata-only state' if a.apply else 'read-only preview without history','downloaded_scores':0,'transcription_jobs_queued':0}))
if __name__=='__main__':main()
