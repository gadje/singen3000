"""One private retained-render acceptance, never a new score transcription.

Use the actual previously reviewed job and unchanged retained native PCM,
with the exact authorized prior layout/metadata archive supplied encrypted
over the existing review relay. The separate probe ledger cannot approve a
normal pipeline source or publication. No model/API calls or edits to the
legacy queue. This tests old verified score -> real private Fly preview.
"""
import contextlib,hashlib,io,json,os,re,shutil,signal,sqlite3,tempfile,zipfile
from pathlib import Path
from pipeline import Pipeline,require,digest
from pipeline_intake import encoded
from pipeline_notation import hold
from preview_client import PreviewClient
from preview_browser import probe
from review_client import Relay,sync_worker
from stage_services import parse,ORIGIN
from worker import exclusive,check_output,connect
from job_format import require_native,job_id,note_grid
from score_prepare import data_sha
from package_player import layout_images,normalise_bound_metadata
from package_split import pack
from pipeline_pcm import pcm_check
from runtime.native_integrity import verify
from publish_split import checked

# Only this separately authorized retained acceptance. Not a queue or
# recurring mutable source list; never used by routine stage_executor.
EXPECTED_JOB='8f59700feae78d2fe4470bed40911abed9e45e22d8fc95604d54b749c92254b6'
EXPECTED_ARCHIVE='655574bc3a387cd758815c1a97484d9847308476e4e428b1b6ab2468245103fe'
MAX_ARCHIVE=8*1024*1024
def sha(x):return hashlib.sha256(x).hexdigest()

def extract_archive(raw,job,dest,expected_archive):
    require(isinstance(raw,bytes) and 0<len(raw)<=MAX_ARCHIVE and sha(raw)==expected_archive,'Exact authorized archive differs')
    dest=Path(dest);dest.mkdir(mode=0o700)
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        rows=z.infolist();names=[x.filename for x in rows]
        require(len(names)==len(set(names)) and 4<=len(names)<=503 and sum(x.file_size for x in rows)<=30*1024*1024,'Invalid private acceptance archive')
        require(all(n in ('reviewed-job.json','player-metadata.json','layout/layout.json') or re.fullmatch(r'layout/system-\d{1,3}\.png',n) for n in names),'Unexpected acceptance archive member')
        for x in rows:
            require(not x.is_dir() and x.file_size>0 and (x.external_attr>>16)&0o170000 in (0,0o100000),'Unsafe archive item')
            target=dest/x.filename;target.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
            data=z.read(x);require(len(data)==x.file_size,'Invalid archive member size');target.write_bytes(data)
    prior=require_native(json.loads((dest/'reviewed-job.json').read_text()));require(prior==job and job_id(prior)==job_id(job),'Prior verified job differs')
    meta=json.loads((dest/'player-metadata.json').read_text())
    require(data_sha(meta)==job['player_metadata_sha256'] and meta['sha256']==job['source_sha256'],'Prior exact player metadata differs')
    clean=normalise_bound_metadata(meta,job)
    layout,images=layout_images(dest/'layout/layout.json',job['source_sha256'],len(clean['printedBars']))
    require(set(names)=={'reviewed-job.json','player-metadata.json','layout/layout.json',*{'layout/'+s['file'] for s in layout['systems']}},'Archive includes unreviewed layout files')
    return {'notes':sum(len(note_grid(x)) for x in job['parts']),'parts':len(job['parts']),'systems':len(images),'source':job['source_sha256']}

def prepare_request(p,job,expected_archive):
    """Use review relay strictly as an authenticated encrypted file handoff."""
    profile=digest({'format':'ueben-retained-preview-test-1','native':job_id(job),'archive_sha':expected_archive})
    ident,_=p.register(job['source_sha256'],profile)
    stage=p.stage(ident,'source')
    if stage['correction_sha']:
        m=json.loads(p.artifact(stage['correction_sha']).read_text())
        return ident,p.artifact(m['artifact_sha']).read_bytes()
    if stage['state']=='pending':
        c=p.claim(stages=['source']);require(c and c['job']==ident,'Unexpected test ledger')
        h=p.put_artifact(encoded({'format':'ueben-retained-preview-input-request-1','source_sha':job['source_sha256'],'native_job_id':job_id(job),'archive_sha':expected_archive,'scope':'private staging only; existing reviewed layout and metadata'}))
        hold(p,c,'Send exact previously approved private acceptance archive; not a new transcription', [h])
    else:require(stage['state']=='held','Unexpected acceptance request state')
    return ident,None

def read_retained(root,full_qa=True):
    dbpath=root/'queue.sqlite3'
    with contextlib.closing(sqlite3.connect(dbpath.as_uri()+'?mode=ro',uri=True)) as db:
        db.row_factory=sqlite3.Row;rows=db.execute('SELECT * FROM jobs').fetchall()
        require(len(rows)==1 and rows[0]['id']==EXPECTED_JOB and rows[0]['state']=='Needs review' and rows[0]['attempt']==1,'Expected unchanged retained native test only')
        result=dict(rows[0]);job=require_native(json.loads(result['payload']))
        require(job_id(job)==EXPECTED_JOB and len(job['parts'])==8 and sum(len(note_grid(x)) for x in job['parts'])==932,'Wrong exact prior job')
        output=(root/result['output']).resolve(strict=True);require(output.is_relative_to(root/'outputs'),'Unexpected native candidate path')
        report=check_output(output,job,EXPECTED_JOB)
        if full_qa:
            require(report['native_model_fingerprints']==verify(root/'runtime'),'Actual runtime fingerprints differ')
            checks=pcm_check(output,job,report)
            require(all(not r['sustained_flags'] and not r['short_flags'] and not r['connection_flags'] and r['rest_noise_samples']==0 and r['peak']<=.90 for r in checks),'Actual retained PCM no longer passes')
        return result,job,output,report

def stage(root,cfg):
    dest=root/'retained-preview-acceptance';dest.mkdir(mode=0o700,exist_ok=True);require(not dest.is_symlink(),'Unsafe probe root')
    key=root/'review-worker-private'/'history-bootstrap-private.pem'
    require(key.is_file() and not key.is_symlink() and key.stat().st_mode&0o077==0,'Missing persistent recipient')
    relay=Relay(cfg['origin'],cfg['review_worker'],platform_token=cfg['sites_dispatch'])
    with exclusive(root/'pipeline-controller.lock'),exclusive(root/'worker.lock'),exclusive(root/'runtime'/'queue.lock'),contextlib.closing(Pipeline(dest/'handoff')) as p:
        row,job,output,report=read_retained(root,full_qa=False)
        ident,raw=prepare_request(p,job,EXPECTED_ARCHIVE)
        sync_worker(p,relay,cfg['dot_review_public_pem'].encode(),key.read_bytes())
        ident,raw=prepare_request(p,job,EXPECTED_ARCHIVE)
        if raw is None:
            open_review=p.db.execute("SELECT id FROM review_outbox WHERE job=? AND status='delivered'",(ident,)).fetchone()
            require(open_review is not None,'No exact encrypted handoff receipt')
            print('RETAINED_PREVIEW_INPUT_REQUESTED:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'),open_review['id'],flush=True)
            return
        # Actual candidate independently verified before creating a preview.
        require(report['native_model_fingerprints']==verify(root/'runtime'),'Actual runtime fingerprints differ')
        checks=pcm_check(output,job,report)
        require(all(not r['sustained_flags'] and not r['short_flags'] and not r['connection_flags'] and r['rest_noise_samples']==0 and r['peak']<=.90 for r in checks),'Actual retained PCM no longer passes')
        package=dest/'package'
        if not package.exists():
            with tempfile.TemporaryDirectory(dir=dest) as d:
                d=Path(d);inputs=d/'inputs';facts=extract_archive(raw,job,inputs,EXPECTED_ARCHIVE)
                # Isolated temporary copy only. The real queue stays Needs
                # review and the new receipt cannot authorize publication.
                copy=d/'native';copy.mkdir(mode=0o700);(copy/'outputs').mkdir();sub=copy/'outputs'/'candidate'
                sub.mkdir()
                for name in ['report.json',*[r['file'] for r in report['parts']]]:
                    f=output/name;require(f.is_file() and not f.is_symlink(),'Unsafe output file');shutil.copyfile(f,sub/name)
                with contextlib.closing(connect(copy)) as db:
                    values={**row,'state':'Approved','output':'outputs/candidate'}
                    cols=tuple(values)
                    db.execute('INSERT INTO jobs('+','.join(cols)+') VALUES ('+','.join('?'*len(cols))+')',tuple(values[k] for k in cols));db.commit()
                require(check_output(sub,job,EXPECTED_JOB)==report,'Copied candidate differs')
                pack(copy,EXPECTED_JOB,inputs/'player-metadata.json',inputs/'layout/layout.json',package)
        actual,receipt=checked(package);require(receipt['source_sha256']==job['source_sha256'] and receipt['job_id']==EXPECTED_JOB and len(receipt['audio'])==8,'Private package identity differs')
        os.environ['UEBEN_PREVIEW_ORIGIN']=ORIGIN
        client=PreviewClient(cfg['origin'],cfg['preview_write'],cfg['preview_read'],platform_token=cfg['sites_dispatch'])
        client.upload(package);obs=client.verify(package);controls=probe(client,receipt,package)
        require(obs['package']==controls['package']==receipt['payload_sha256'] and obs['source']==controls['source']==job['source_sha256'],'Browser and package identity differ')
        after,_,_,report_after=read_retained(root,full_qa=False);require(after==row and report_after==report,'Retained render changed')
        result={'format':'ueben-retained-preview-proof-1','archive_sha':EXPECTED_ARCHIVE,'native_job':EXPECTED_JOB,'package':receipt['payload_sha256'],'stems':8,'notes':932,'private_preview':True,'controls':controls['controls'],'unchanged_queue':True,'source_pdf_reverified':False,'publication':False}
        path=dest/'proof.json';raw=encoded(result)
        if path.exists():require(path.read_bytes()==raw,'Existing private acceptance proof differs')
        else:
            with path.open('xb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        print('RETAINED_PREVIEW_ACCEPTED:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'), '8 stems; 932 notes; exact private browser controls; retained queue unchanged; no publication',flush=True)

def main():
    os.umask(0o077);signal.alarm(900);root=Path('/data')
    require(os.getuid()==0 and os.path.ismount(root) and not root.is_symlink(),'Expected exact encrypted staged volume')
    cfg=parse(os.environ.get('UEBEN_STAGE_SERVICES',''))
    require(not any(os.environ.get(k) for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','UEBEN_PUBLISH_SECRET','UEBEN_REVISION_SECRET','GOOGLE_APPLICATION_CREDENTIALS','FLY_API_TOKEN','GITHUB_TOKEN')),'Unexpected non-staging credentials')
    os.chown(root,10001,10001);os.chmod(root,0o700);os.setgroups([]);os.setgid(10001);os.setuid(10001)
    stage(root,cfg)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('RETAINED_PREVIEW_FAILED:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'),type(exc).__name__,flush=True)
        raise SystemExit(1) from None
