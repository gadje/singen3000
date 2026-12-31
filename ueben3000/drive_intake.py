"""Private metadata queue bootstrap; no score download, transcription, or publish."""
import argparse,contextlib,json,os,sqlite3,time
from pathlib import Path
from collections import Counter
from drive_preview import inventory,classify,check,FILE_ID,OWNER_ID

def config(raw):
    check(isinstance(raw,str) and 0<len(raw)<48000,'Missing bounded private Drive bootstrap config')
    j=json.loads(raw)
    check(isinstance(j,dict) and set(j)=={'format','folder_id','owner_ids','ownership_filter_approved','history'}
          and j['format']=='ueben-drive-config-1' and isinstance(j['folder_id'],str) and FILE_ID.fullmatch(j['folder_id'])
          and isinstance(j['owner_ids'],list) and j['owner_ids'] and len(j['owner_ids'])==len(set(j['owner_ids']))
          and all(isinstance(x,str) and OWNER_ID.fullmatch(x) for x in j['owner_ids'])
          and j['ownership_filter_approved'] is True and isinstance(j['history'],dict),'Invalid or unapproved private Drive config')
    return j
def plan(j,fetcher=None):
    rows,n=inventory(j['folder_id']) if fetcher is None else inventory(j['folder_id'],fetcher)
    result=classify(rows,set(j['owner_ids']),j['history'],True)
    return result,n
def connect(root):
    root.mkdir(exist_ok=True,parents=True,mode=0o700)
    path=root/'drive-metadata.sqlite3'
    check(not path.is_symlink(),'Unsafe metadata database path')
    db=sqlite3.connect(path,timeout=10)
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('CREATE TABLE IF NOT EXISTS drive_candidates(file_id TEXT PRIMARY KEY,filename TEXT NOT NULL,parent_id TEXT NOT NULL,classification TEXT NOT NULL,active INTEGER NOT NULL,first_seen REAL NOT NULL,last_seen REAL NOT NULL,score_sha256 TEXT,content_reviewed INTEGER NOT NULL DEFAULT 0)')
    return db
def apply(db,rows):
    """Atomically refresh metadata only, preserving future content decisions."""
    now=time.time();counts=Counter()
    with db:
        db.execute('BEGIN IMMEDIATE')
        # A file no longer listed is held; never delete existing work/history.
        db.execute('UPDATE drive_candidates SET active=0')
        for r in rows:
            if r['mime']!='application/pdf':continue
            active=int(r['status'].startswith('provisional eligible:'))
            db.execute('''INSERT INTO drive_candidates(file_id,filename,parent_id,classification,active,first_seen,last_seen)
                VALUES (?,?,?,?,?,?,?) ON CONFLICT(file_id) DO UPDATE SET filename=excluded.filename,parent_id=excluded.parent_id,
                classification=excluded.classification,active=excluded.active,last_seen=excluded.last_seen''',
                (r['file_id'],r['filename'],r['parent_id'],r['status'],active,now,now))
            counts[r['status']]+=1
    return counts

def main():
    os.umask(0o077);p=argparse.ArgumentParser(description=__doc__);p.add_argument('--apply',action='store_true');p.add_argument('--data',type=Path);a=p.parse_args()
    j=config(os.environ.get('UEBEN_DRIVE_CONFIG',''));rows,n=plan(j)
    # No credentials or personal file metadata in logs. No actual score queued
    # until content review, rights and SHA dedup gate in separate intake stage.
    if a.apply:
        check(a.data is not None,'Explicit private metadata queue path required')
        with contextlib.closing(connect(a.data.resolve())) as db:counts=apply(db,rows)
    else:counts=Counter(r['status'] for r in rows if r['mime']=='application/pdf')
    print(json.dumps({'folders':n,'pdf_counts':dict(counts),'mode':'metadata-only state' if a.apply else 'read-only preview','downloaded_scores':0,'transcription_jobs_queued':0}))
if __name__=='__main__':main()
