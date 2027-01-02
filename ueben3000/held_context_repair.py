"""One separately bounded, deterministic repair of an exact held native candidate.

This path never approves audio. It can submit a narrowly scoped local repair
as a new input to the existing independent QA stage, after strictly improved
PCM is verified and the exact still-pending remote review is withdrawn.
"""
import contextlib,json,time
from pathlib import Path
from pipeline import require,digest,tx
from pipeline_intake import encoded
from pipeline_native import compiled,row_exact,checked_output,exact_candidate,snapshot
from pipeline_pcm import pcm_check
import worker


def held_quality(p,j):
    row=p.db.execute("SELECT * FROM review_outbox WHERE job=? AND stage='audio_qa' AND status='delivered'",(j,)).fetchall()
    require(len(row)==1,'Expected one delivered audio QA hold')
    r=row[0];ev=json.loads(p.artifact(r['evidence_sha']).read_text())
    require(ev['job']==j and ev['stage']=='audio_qa' and ev['input_sha']==r['input_sha']==p.stage(j,'audio_qa')['input_sha'],'Held QA scope changed')
    found=[]
    for h in ev['artifacts']:
        f=p.artifact(h)
        with f.open('rb') as s: prefix=s.read(1)
        if prefix==b'{':
            v=json.loads(f.read_text())
            if v.get('format')=='ueben-pcm-qa-1':found.append((h,v))
    require(len(found)==1,'Expected exact QA measurement')
    t=p.db.execute('SELECT envelope_sha FROM review_transfer WHERE id=?',(r['id'],)).fetchone()
    require(t is not None,'Missing exact encrypted review transfer')
    return r,*found[0],t['envelope_sha']


def compare_checks(old,new):
    """Strict improvement in flagged sustained note identities, no other regressions."""
    before=after=0
    for a,b in zip(old,new,strict=True):
        require(a['part']==b['part'] and a['notes']==b['notes'] and a['short_checked']==b['short_checked'],'QA scope differs')
        x={f['note_index'] for f in a['sustained_flags']};y={f['note_index'] for f in b['sustained_flags']}
        require(y<=x and set(b['short_flags'])<=set(a['short_flags']) and set(b['connection_flags'])<=set(a['connection_flags']) and b['rest_noise_samples']<=a['rest_noise_samples'] and b['peak']<=.90,'Context candidate introduced other QA flags')
        before+=len(x);after+=len(y)
    require(after<before,'Context candidate did not improve sustained QA')
    return before,after


def exact_status(relay,issue,envelope):
    status=relay.request('status',issue)
    if status is None:return None
    require(status['id']==issue and status['evidence_sha']==envelope,'Review changed remotely')
    return status['state']


def attempt(p,j,root,relay):
    """Called under controller exclusive lock, once per job by explicit policy.

    Return status only (no score, audio, or credentials in logs). A crash after
    repair selection is reconciled from exact saved output lineage, never by
    repeating inference. If remote review is corrected concurrently, restore
    the old native row and retain the new files, untouched, for reconciliation.
    """
    if p.stage(j,'audio_qa')['state']!='held':return 'not_held'
    r,qsha,q,envelope=held_quality(p,j);issue=r['id'];root=Path(root).resolve()
    c,job=compiled(p,j);ident=c['native_job_id'];require(q['source_sha']==c['source_sha'] and q['candidate']['native_job_id']==ident,'Foreign QA candidate')
    require(len(q['checks'])==len(job['parts']),'QA scope differs')
    count=sum(len(x['sustained_flags']) for x in q['checks'])
    # The isolated extension addresses a small stubborn set, never rerenders a
    # score with broad problems. Other QA categories retain their existing hold.
    if not 1<=count<=3 or any(x['short_flags'] or x['rest_noise_samples'] or x['connection_flags'] or x['peak']>.90 for x in q['checks']):return 'not_eligible'
    p.db.execute('''CREATE TABLE IF NOT EXISTS native_context_attempt(job TEXT PRIMARY KEY,issue TEXT NOT NULL,quality_sha TEXT NOT NULL,old_output TEXT NOT NULL,old_log TEXT,old_updated REAL NOT NULL,started REAL NOT NULL,status TEXT NOT NULL,correction_sha TEXT,new_output TEXT)''')
    with contextlib.closing(worker.connect(root)) as db:
        a=p.db.execute('SELECT * FROM native_context_attempt WHERE job=?',(j,)).fetchone()
        row=row_exact(db,ident,job)
        if a is None:
            initial_status=exact_status(relay,issue,envelope)
            if initial_status in ('corrected','consumed'):return 'external_review'
            if initial_status!='pending':return 'transport_pending'
            with worker.exclusive(root/'worker.lock'):
                output,report=checked_output(root,row,job);exact_candidate(p,output,report,q['candidate'])
            require(row['state']=='Needs review','Native row no longer held')
            with tx(p.db):p.db.execute('INSERT INTO native_context_attempt VALUES(?,?,?,?,?,?,?,?,NULL,NULL)',(j,issue,qsha,row['output'],row['log'],row['updated'],time.time(),'started'))
            # This is the single newly authorized context-only pass. The
            # original two-round native consonant repair ledger is untouched.
            n,m=worker.repair(root,db,ident,context_only=True)
            if m>=n:
                require(row_exact(db,ident,job)['output']==row['output'],'Failed repair changed candidate')
                with tx(p.db):p.db.execute("UPDATE native_context_attempt SET status='nochange' WHERE job=?",(j,))
                return 'nochange'
            a=p.db.execute('SELECT * FROM native_context_attempt WHERE job=?',(j,)).fetchone()
        if a['issue']!=issue or a['quality_sha']!=qsha:return 'already_attempted'
        if a['status'] in ('nochange','interrupted','conflict','resolved'):return a['status']
        row=row_exact(db,ident,job);require(row['state']=='Needs review','Native row changed during context repair')
        if a['status']=='started':
            if row['output']==a['old_output']:
                with tx(p.db):p.db.execute("UPDATE native_context_attempt SET status='interrupted' WHERE job=?",(j,))
                return 'interrupted'
            # Adopt only an exact candidate produced by the newly scoped
            # context variant; original output remains immutable on volume.
            with worker.exclusive(root/'worker.lock'):
                output,report=checked_output(root,row,job);old=json.loads(p.artifact(q['candidate']['report_sha']).read_text())
                require(old['native_model_fingerprints']==report['native_model_fingerprints'],'Native profile changed')
                for x,y in zip(old['parts'],report['parts'],strict=True):
                    if x['sha256']==y['sha256']:continue
                    h=y.get('repair_history',[]);require(h and h[-1]['source_sha256']==x['sha256'] and h[-1]['repairs'] and all(z['kind']=='native-context-window' for z in h[-1]['repairs']),'Unrelated repair lineage')
                checks=pcm_check(output,job,report);before,after=compare_checks(q['checks'],checks)
                candidate=snapshot(p,output,report)
                proof=p.put_artifact(encoded({'format':'ueben-native-context-repair-1','source_sha':c['source_sha'],'old_quality_sha':qsha,'old_candidate':q['candidate'],'new_candidate':candidate,'checks':checks,'before':before,'after':after}))
                correction=p.put_artifact(encoded({'format':'ueben-review-correction-1','issue_id':issue,'input_sha':r['input_sha'],'evidence_sha':r['evidence_sha'],'artifact_sha':proof}))
            with tx(p.db):p.db.execute("UPDATE native_context_attempt SET status='prepared',correction_sha=?,new_output=? WHERE job=? AND status='started'",(correction,row['output'],j))
            a=p.db.execute('SELECT * FROM native_context_attempt WHERE job=?',(j,)).fetchone()
        require(a['status']=='prepared' and row['output']==a['new_output'],'Prepared candidate changed')
        # Re-verify prepared candidate after any crash before the exact remote
        # compare-and-swap withdraw. No decryption of external review required.
        corr=json.loads(p.artifact(a['correction_sha']).read_text());proof=json.loads(p.artifact(corr['artifact_sha']).read_text())
        with worker.exclusive(root/'worker.lock'):
            output,report=checked_output(root,row,job);exact_candidate(p,output,report,proof['new_candidate'])
        status=exact_status(relay,issue,envelope)
        if status=='pending':
            try:relay.withdraw(issue,envelope)
            except Exception:return 'transport_pending'
            status=exact_status(relay,issue,envelope)
        if status in ('corrected','consumed'):
            # Outside our authority to overwrite a competing exact correction.
            with worker.exclusive(root/'worker.lock'),db:
                db.execute('BEGIN IMMEDIATE')
                changed=db.execute("UPDATE jobs SET output=?,log=?,updated=? WHERE id=? AND state='Needs review' AND output=?",(a['old_output'],a['old_log'],a['old_updated'],ident,a['new_output'])).rowcount
                require(changed==1,'Conflicting native row changed')
            with tx(p.db):p.db.execute("UPDATE native_context_attempt SET status='conflict' WHERE job=?",(j,))
            return 'conflict'
        if status!='withdrawn':return 'transport_pending'
        p.resolve(issue,a['correction_sha'])
        with tx(p.db):p.db.execute("UPDATE native_context_attempt SET status='resolved' WHERE job=?",(j,))
        return 'resolved'
