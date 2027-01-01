"""One authorized, previously unprocessed Drive PDF into private source ledger.

Only runs after the exact authenticated metadata/owner mapping proof. No
provider, inference, production queue or publication. Ordinary review gates
remain intact; raw PDF is transferred only by the encrypted Dot review relay.
"""
import contextlib,os,signal,json,re
from pathlib import Path
from pipeline import Pipeline,require,digest,tx
from pipeline_intake import source_manifest
from pipeline_compile import native_profile
from pipeline_runner import Runner
from drive_intake import config,connect
from drive_authorized_inventory import refresh,mapped_permissions
from drive_identity import DriveIdentity
from drive_source import DriveReader,scope,acquire
from stage_services import parse
from review_client import Relay,sync_worker
from worker import exclusive
MAX_REVIEW_PDF=5*1024*1024

def select_and_admit(p,db,raw_cfg,reader):
    cfg=config(raw_cfg);ids=mapped_permissions(db,cfg);require(ids is not None,'Official owner proof required before source acquisition')
    db.row_factory=__import__('sqlite3').Row
    p.db.execute('CREATE TABLE IF NOT EXISTS trial_selection(singleton INTEGER PRIMARY KEY CHECK(singleton=1),file_id TEXT NOT NULL,version TEXT NOT NULL,md5 TEXT NOT NULL,size TEXT NOT NULL)')
    selected=p.db.execute('SELECT * FROM trial_selection WHERE singleton=1').fetchone()
    if selected is None:
        refresh(db,cfg,reader)
        candidates=db.execute('''SELECT c.* FROM drive_candidates c JOIN drive_processing q ON q.file_id=c.file_id
          WHERE c.active=1 AND c.classification LIKE 'provisional eligible:%' AND c.content_reviewed=0
          AND c.score_sha256 IS NULL AND q.state='Pending content verification' AND q.source_sha256 IS NULL
          ORDER BY c.first_seen,c.filename COLLATE NOCASE,c.file_id LIMIT 100''').fetchall()
        for row in candidates:
            size,version,md5=scope(reader.metadata(row['file_id']),row['file_id'],row,cfg,ids)
            if int(size)>MAX_REVIEW_PDF:continue
            with tx(p.db):p.db.execute('INSERT INTO trial_selection VALUES(1,?,?,?,?)',(row['file_id'],version,md5,size))
            selected=p.db.execute('SELECT * FROM trial_selection WHERE singleton=1').fetchone();break
        require(selected is not None,'No bounded eligible unprocessed source')
    ident=selected['file_id'];row=db.execute('SELECT * FROM drive_candidates WHERE file_id=?',(ident,)).fetchone()
    require(row is not None and row['active']==1 and row['classification'].startswith('provisional eligible:'),'Selected candidate no longer eligible')
    before=scope(reader.metadata(ident),ident,row,cfg,ids)
    require(before==(selected['size'],selected['version'],selected['md5']),'Selected source changed; reconcile instead of selecting another')
    prior=p.db.execute('SELECT id FROM pipeline_jobs').fetchall()
    if prior:
        require(len(prior)==1,'Expected isolated acceptance ledger')
        j=prior[0]['id'];_,m=source_manifest(p,j)
        require(m['origin']=={'provider':'drive','locator':ident,'version':selected['version']},'Existing trial source differs')
        return j,False
    return acquire(p,db,raw_cfg,reader,ident,digest(native_profile()),authorized_source=True)

def stage(root):
    require(not any(os.environ.get(k) for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','UEBEN_PUBLISH_SECRET','UEBEN_REVISION_SECRET','GOOGLE_APPLICATION_CREDENTIALS','FLY_API_TOKEN','GITHUB_TOKEN')),'Unexpected non-staging credentials')
    cfg=parse(os.environ.get('UEBEN_STAGE_SERVICES',''));key=root/'review-worker-private'/'history-bootstrap-private.pem'
    require(key.is_file() and not key.is_symlink() and key.stat().st_mode&0o077==0,'Persistent worker review recipient missing')
    dest=root/'novel-source-acceptance';dest.mkdir(mode=0o700,exist_ok=True);require(not dest.is_symlink(),'Unsafe probe root')
    with exclusive(root/'pipeline-controller.lock'),contextlib.closing(Pipeline(dest/'ledger')) as p,contextlib.closing(connect(root/'drive-intake')) as db,contextlib.closing(DriveIdentity(os.environ.get('UEBEN_DRIVE_SERVICE_ACCOUNT',''))) as identity:
        j,_=select_and_admit(p,db,os.environ.get('UEBEN_DRIVE_CONFIG',''),DriveReader(identity.token))
        runner=Runner(p,root)
        for _ in range(3):
            step=runner.run_one({'source','rights','layout'})
            if step is None:break
            require(step['job']==j and step['state'] in ('done','held'),'Source stage unresolved; reconcile')
        require(p.stage(j,'source')['state']=='done' and p.stage(j,'rights')['state']=='held' and p.stage(j,'layout')['state']=='held','Expected private source verified with rights and scope review held')
        relay=Relay(cfg['origin'],cfg['review_worker'],platform_token=cfg['sites_dispatch'])
        sync_worker(p,relay,cfg['dot_review_public_pem'].encode(),key.read_bytes())
        out={r['stage']:r['id'] for r in p.db.execute("SELECT id,stage FROM review_outbox WHERE job=? AND status='delivered'",(j,))}
        require(set(out)=={'rights','layout'},'Exact review receipts missing')
        print('NOVEL_SOURCE_REVIEW_READY:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'),json.dumps(out,sort_keys=True),flush=True)

def main():
    os.umask(0o077);signal.alarm(300);root=Path('/data')
    require(os.getuid()==0 and os.path.ismount(root) and not root.is_symlink(),'Expected exact private staged volume')
    os.chown(root,10001,10001);os.chmod(root,0o700);os.setgroups([]);os.setgid(10001);os.setuid(10001)
    stage(root)
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('NOVEL_SOURCE_REVIEW_FAILED:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'),type(exc).__name__,flush=True)
        raise SystemExit(1) from None
