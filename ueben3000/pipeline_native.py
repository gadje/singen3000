"""Private native worker adapters, with exact render identities and independent PCM QA.

No inference happens unless the persistent runtime passes locked verification.
The native worker queue is a private execution journal, not a second scheduler:
only the exact stage-owned job can be claimed or adopted. No automatic retry of
a failed or interrupted native attempt. Separate audio QA and package stages.
"""
import contextlib,hashlib,json,math,tempfile,time
from pathlib import Path
import numpy as np
from scipy.io.wavfile import read
from scipy.signal import correlate
from pipeline import require,tx,GATES
from pipeline_intake import encoded
from pipeline_notation import dependency,hold,receipt
from pipeline_compile import require_profile
from pipeline_display import materialize_layout
from job_format import require_native,job_id,note_grid,canonical
import worker
from pipeline_pcm import short_ok,pcm_check

def compiled(p,job):
    c=dependency(p,job,'compile');require(c['format']=='ueben-pipeline-compile-1','Wrong compile receipt')
    j=require_native(json.loads(p.artifact(c['native_job_sha']).read_text()))
    require(job_id(j)==c['native_job_id'] and j['source_sha256']==c['source_sha'],'Compiled job differs')
    require_profile(p,job)
    return c,j

def row_exact(db,ident,job):
    r=db.execute('SELECT * FROM jobs WHERE id=?',(ident,)).fetchone()
    require(r is not None and bytes(r['payload'])==canonical(job),'Native queue input differs')
    return r

def checked_output(root,r,job,allow_flags=True):
    require(r['state'] in ('Needs review','Approved') and isinstance(r['output'],str),'No completed native candidate')
    output=(root/r['output']).resolve(strict=True)
    require(output.is_relative_to(root/'outputs') and output.is_dir(),'Unsafe native output path')
    report=worker.check_output(output,job,r['id'],allow_review_flags=allow_flags)
    return output,report

def snapshot(p,output,report):
    items=[]
    for part in report['parts']:
        h=p.put_artifact((output/part['file']).read_bytes());require(h==part['sha256'],'Native stem changed during snapshot')
        items.append({'part':part['part'],'sha':h})
    return {'native_job_id':report['job_id'],'report_sha':p.put_artifact(encoded(report)),'stems':items}

def exact_candidate(p,output,report,expected):
    require(report['job_id']==expected['native_job_id'] and json.loads(p.artifact(expected['report_sha']).read_text())==report,'Native report differs from stage receipt')
    for s,r in zip(expected['stems'],report['parts'],strict=True):
        require(s=={'part':r['part'],'sha':r['sha256']} and p.artifact(s['sha']).stat().st_size==(output/r['file']).stat().st_size,'Native candidate differs from stage receipt')

def do_render(p,claim,root,*,reconciled=False):
    require(claim['stage']=='render','Wrong native render claim');p.owned(claim['job'],'render',claim['token'],reconcile=reconciled)
    c,job=compiled(p,claim['job']);ident=c['native_job_id'];root=Path(root).resolve()
    with contextlib.closing(worker.connect(root)) as db,worker.exclusive(root/'worker.lock') as owner:
        runtime=worker.install_scripts(root)
        # Full locked archive/graph/config verification and exact fingerprints,
        # even when adopting a previous completed job rather than rendering.
        from runtime.native_integrity import verify
        with worker.exclusive(runtime/'queue.lock'):fingerprints=verify(runtime)
        if not reconciled:worker.enqueue(db,job)
        row=row_exact(db,ident,job)
        if row['state']=='Queued':
            require(not reconciled,'No completed exact render to reconcile')
            p.owned(claim['job'],'render',claim['token'])
            with db:
                db.execute('BEGIN IMMEDIATE')
                require(db.execute("UPDATE jobs SET state='Rendering',attempt=attempt+1,updated=?,error=NULL WHERE id=? AND state='Queued'",(time.time(),ident)).rowcount==1,'Exact native claim failed')
            require(worker.render(root,runtime,db,row,owner),'Native attempt failed; inspect private worker log before retry')
            row=row_exact(db,ident,job)
        # Failed or interrupted work is deliberately not retried here.
        output,report=checked_output(root,row,job)
        require(report['native_model_fingerprints']==fingerprints,'Native graph fingerprints do not match installed exact runtime')
        artifact={'format':'ueben-pipeline-render-1','source_sha':c['source_sha'],'compile_sha':digest_json(c),**snapshot(p,output,report)}
        h=p.put_artifact(encoded(artifact))
        p.complete(claim['job'],'render',claim['token'],{'job':claim['job'],'stage':'render','input_sha':claim['input_sha'],'artifact_sha':h,'checks':{k:True for k in GATES['render']}},reconciled=reconciled);return h

def digest_json(obj):
    from pipeline import digest
    return digest(obj)

def do_audio_qa(p,claim,root):
    require(claim['stage']=='audio_qa','Wrong audio QA claim');p.owned(claim['job'],'audio_qa',claim['token'])
    c,job=compiled(p,claim['job']);before=dependency(p,claim['job'],'render')
    require(before['format']=='ueben-pipeline-render-1' and before['compile_sha']==digest_json(c),'Render input mismatch')
    root=Path(root).resolve();ident=c['native_job_id']
    with contextlib.closing(worker.connect(root)) as db:
        with worker.exclusive(root/'worker.lock'):
            row=row_exact(db,ident,job);output,report=checked_output(root,row,job)
            # Original candidate is immutable; if interrupted QA already
            # repaired it, require the original evidence to remain intact
            # and compare each accepted repair's exact prior SHA chain.
            original=json.loads(p.artifact(before['report_sha']).read_text())
            require(original['native_model_fingerprints']==report['native_model_fingerprints'],'Repair model fingerprint changed')
            require(report['job_id']==before['native_job_id'],'Native candidate identity changed')
            for old,new,s in zip(original['parts'],report['parts'],before['stems'],strict=True):
                require(p.artifact(s['sha']).is_file() and old['sha256']==s['sha'],'Original stem evidence missing')
                if old['sha256']!=new['sha256']:
                    history=new.get('repair_history',[]);require(history and any(h['source_sha256']==old['sha256'] for h in history),'Repair lineage missing')
                    require({f['note_index'] for f in new['sustained_flags']}<{f['note_index'] for f in old['sustained_flags']},'Repair did not strictly reduce flags')
            checks=pcm_check(output,job,report)
        p.db.execute('CREATE TABLE IF NOT EXISTS native_qa_attempts(job TEXT NOT NULL,report_sha TEXT NOT NULL,started REAL NOT NULL,PRIMARY KEY(job,report_sha))')
        # At most two explicit bounded repair rounds, and only for measurable
        # sustained flags. Independent PCM checks decide acceptance.
        for _ in range(2):
            if not any(r['sustained_flags'] for r in checks):break
            p.owned(claim['job'],'audio_qa',claim['token'])
            with tx(p.db):
                p.owned(claim['job'],'audio_qa',claim['token'])
                report_sha=digest_json(report)
                prior=p.db.execute('SELECT COUNT(*) FROM native_qa_attempts WHERE job=?',(claim['job'],)).fetchone()[0]
                exists=p.db.execute('SELECT 1 FROM native_qa_attempts WHERE job=? AND report_sha=?',(claim['job'],report_sha)).fetchone()
                if exists or prior>=2:break
                p.db.execute('INSERT INTO native_qa_attempts VALUES(?,?,?)',(claim['job'],report_sha,time.time()))
            n,m=worker.repair(root,db,ident)
            with worker.exclusive(root/'worker.lock'):
                row=row_exact(db,ident,job);output,report=checked_output(root,row,job);checks=pcm_check(output,job,report)
            if m>=n:break
        with worker.exclusive(root/'worker.lock'):
            row=row_exact(db,ident,job);output,report=checked_output(root,row,job);checks=pcm_check(output,job,report)
            candidate=snapshot(p,output,report)
            quality=p.put_artifact(encoded({'format':'ueben-pcm-qa-1','source_sha':c['source_sha'],'candidate':candidate,'checks':checks}))
            if any(r['sustained_flags'] or r['short_flags'] or r['rest_noise_samples'] or r['connection_flags'] or r['peak']>.90 for r in checks):
                # Relay bounded excerpts, not full multi-minute WAV files.
                clips=[]
                import io,wave
                for part,r in zip(job['parts'],checks):
                    _,pcm=read(output/(part['part']+'.wav'))
                    indices=sorted(set([f['note_index'] for f in r['sustained_flags']]+r['short_flags']+r['connection_flags']))
                    for i in indices[:4]:
                        n=note_grid(part)[i];a=max(0,n['start_frame']*job['hop_size']-job['sample_rate']//4);b=min(len(pcm),n['end_frame']*job['hop_size']+job['sample_rate']//4,a+job['sample_rate']*4)
                        buf=io.BytesIO()
                        with wave.open(buf,'wb') as w:w.setparams((1,2,job['sample_rate'],0,'NONE','not compressed'));w.writeframes(pcm[a:b].tobytes())
                        clips.append({'part':part['part'],'note_index':i,'start_sample':a,'audio_sha':p.put_artifact(buf.getvalue())})
                    if len(clips)>=12:break
                clip_sha=p.put_artifact(encoded({'format':'ueben-qa-clips-1','quality_sha':quality,'clips':clips}))
                return hold(p,claim,'Unresolved pitch, short note, rest or connection quality issue; do not approve this candidate',[quality,clip_sha,*(s['audio_sha'] for s in clips)])
            worker.check_output(output,job,ident)
            p.owned(claim['job'],'audio_qa',claim['token'])
            if row['state']=='Needs review':worker.change_state(db,ident,'Needs review','Approved')
            h=p.put_artifact(encoded({'format':'ueben-pipeline-audio-qa-1','compile_sha':digest_json(c),'quality_sha':quality,**candidate}))
            receipt(p,claim,h);return h

def do_package(p,claim,root):
    require(claim['stage']=='package','Wrong package claim');p.owned(claim['job'],'package',claim['token'])
    c,job=compiled(p,claim['job']);qa=dependency(p,claim['job'],'audio_qa');require(qa['format']=='ueben-pipeline-audio-qa-1' and qa['compile_sha']==digest_json(c),'Wrong QA dependency')
    root=Path(root).resolve();ident=c['native_job_id']
    from package_split import pack
    from publish_split import checked
    with worker.exclusive(root/'worker.lock'),contextlib.closing(worker.connect(root)) as db,tempfile.TemporaryDirectory(dir=p.root) as d:
        row=row_exact(db,ident,job);require(row['state']=='Approved','Native QA approval missing')
        output,report=checked_output(root,row,job,False);exact_candidate(p,output,report,qa)
        folder=Path(d);layout=materialize_layout(p,claim['job'],folder/'layout',private_preview=True);meta=folder/'meta.json';meta.write_bytes(p.artifact(c['metadata_sha']).read_bytes())
        dest=folder/'package';pack(root,ident,meta,layout,dest,private_preview=True);checked(dest,private_preview=True)
        items={f.name:p.put_artifact(f.read_bytes()) for f in sorted(dest.iterdir())}
        h=p.put_artifact(encoded({'format':'ueben-pipeline-package-1','source_sha':c['source_sha'],'compile_sha':digest_json(c),'qa_sha':digest_json(qa),'assets':items}))
        receipt(p,claim,h);return h
