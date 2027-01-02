"""One bounded stage invocation with continuous fenced heartbeat, private inputs,
and explicit failure reconciliation. No run loop automatically retries effects."""
import contextlib,json,threading,time
from pathlib import Path
from pipeline import Pipeline,require,tx,now,DAG,digest as digest_reference
from pipeline_intake import do_source,do_rights,encoded
from pipeline_notation import do_layout,do_transcribe,do_verify,do_reuse_verified,dependency,hold,polyphony_layout
from pipeline_compile import do_compile
from pipeline_display import do_display
from pipeline_native import do_render,do_audio_qa,do_package
from preview_client import stage_player

INPUTS={'layout':{'scope_sha'},'transcribe':{'existing_review_sha'},'verify':{'reference_sha'},'compile':{'split_sha','pron_sha','timing_sha'},'display':{'geometry_sha'},'publish':{'target_sha'}}
def set_stage_inputs(p,job,stage,values):
    require(stage in INPUTS and set(values)<=INPUTS[stage],'Unexpected adapter input')
    for h in values.values():p.artifact(h)
    p.db.execute('CREATE TABLE IF NOT EXISTS adapter_inputs(job TEXT NOT NULL,stage TEXT NOT NULL,inputs TEXT NOT NULL,PRIMARY KEY(job,stage))')
    with tx(p.db):
        require(p.stage(job,stage)['state']=='pending','Inputs fixed when stage is claimed')
        payload=json.dumps(values,sort_keys=True)
        old=p.db.execute('SELECT inputs FROM adapter_inputs WHERE job=? AND stage=?',(job,stage)).fetchone()
        require(old is None or old['inputs']==payload,'Adapter inputs already fixed; use source-bound review correction instead')
        p.db.execute('INSERT OR IGNORE INTO adapter_inputs VALUES(?,?,?)',(job,stage,payload))

def get_inputs(p,job,stage):
    p.db.execute('CREATE TABLE IF NOT EXISTS adapter_inputs(job TEXT NOT NULL,stage TEXT NOT NULL,inputs TEXT NOT NULL,PRIMARY KEY(job,stage))')
    r=p.db.execute('SELECT inputs FROM adapter_inputs WHERE job=? AND stage=?',(job,stage)).fetchone()
    return json.loads(r['inputs']) if r else {}

@contextlib.contextmanager
def heartbeat(p,claim,lease=180,interval=30):
    stop=threading.Event();errors=[]
    def maintain():
        with contextlib.closing(Pipeline(p.root)) as other:
            while not stop.wait(interval):
                try:other.heartbeat(claim['job'],claim['stage'],claim['token'],lease)
                except Exception:
                    if other.stage(claim['job'],claim['stage'])['state']=='running':errors.append('Stage heartbeat failed')
                    break
    t=threading.Thread(target=maintain,daemon=True);t.start()
    try:yield
    finally:
        stop.set();t.join()
    require(not errors,'Stage heartbeat failed; reconcile before retry')

def reference_evidence(p,layout,draft,extra=()):
    """Bounded exact source + layout allows independent review of ALL crops."""
    base=[p.put_artifact(encoded(draft)),p.put_artifact(encoded(layout))]
    # Encrypted review transport base64 encodes each object before encryption;
    # cap raw evidence conservatively to keep the 8MiB plaintext bound.
    limit=5*1024*1024
    size=sum(p.artifact(h).stat().st_size for h in base)
    require(size<limit,'Reference metadata exceeds review packet bound; isolate passage')
    candidates=[*extra,layout['source_sha'],*[x['crop_sha'] for x in layout['chunks']]]
    for h in candidates:
        if h in base:continue
        n=p.artifact(h).stat().st_size
        if size+n>limit:continue
        base.append(h);size+=n
        # The exact PDF and all crop geometry are sufficient to regenerate
        # *every* original crop; do not send redundant image bytes.
        if h==layout['source_sha']:break
    return base

def validate_reference_candidate(layout,candidate):
    from gpt_real_benchmark import norm,full_tie_consensus
    require(isinstance(candidate,dict) and set(candidate)=={'format','source_sha','layout_sha','method','readings'} and candidate['format']=='ueben-independent-notation-reference-1' and candidate['source_sha']==layout['source_sha'] and candidate['layout_sha']==digest_reference(layout) and candidate['method'] in ('verified-exact-edition','independent-visual-source-review'),'Reference scope differs')
    require(isinstance(candidate['readings'],list) and len(candidate['readings'])==len(layout['chunks']),'Reference coverage differs')
    records=[]
    for r,ch in zip(candidate['readings'],layout['chunks']):
        require(set(r)=={'spec','draft'} and r['spec']==ch['spec'],'Reference crop scope differs')
        records.append({'spec':r['spec'],'agreed':norm(r['spec'],r['draft'])})
    require(full_tie_consensus(records),'Reference has unresolved cross-system ties')

class Runner:
    def __init__(self,p,root,provider_factory=None,*,preview_client=None,playback_probe=None,publisher=None):
        self.p=p;self.root=Path(root);self.provider_factory=provider_factory
        self.preview_client=preview_client;self.playback_probe=playback_probe;self.publisher=publisher
    def dispatch(self,c):
        p=self.p;j=c['job'];s=c['stage'];i=get_inputs(p,j,s)
        if s=='source':return do_source(p,c)
        if s=='rights':return do_rights(p,c)
        if s in ('layout','transcribe'):
            if s=='transcribe' and i.get('existing_review_sha'):
                return do_reuse_verified(p,c,i['existing_review_sha'])
            if s=='layout' and not i.get('scope_sha') and not c.get('correction_sha'):
                source=dependency(p,j,'source')
                return hold(p,c,'Exact score metadata and page/notation scope needed',[source['intake_sha'],source['source_sha']])
            provider=self.provider_factory(p,c) if self.provider_factory else None
            if s=='layout':return do_layout(p,c,i.get('scope_sha'),provider)
            return do_transcribe(p,c,provider)
        if s=='verify':
            draft=dependency(p,j,'transcribe');reference=i.get('reference_sha') or draft.get('reference_sha')
            p.db.execute('CREATE TABLE IF NOT EXISTS acquired_reference(job TEXT PRIMARY KEY,reference_sha TEXT NOT NULL,correction_sha TEXT NOT NULL)')
            saved=p.db.execute('SELECT reference_sha,correction_sha FROM acquired_reference WHERE job=?',(j,)).fetchone()
            if saved:
                require(reference in (None,saved['reference_sha']),'Independent reference changed')
                reference=saved['reference_sha']
                if c.get('correction_sha')==saved['correction_sha']:c={**c,'correction_sha':None}
            if reference is None and c.get('correction_sha'):
                # Initial reference acquisition is distinct from correcting an
                # already supplied reference. The correction must itself be
                # the source-bound independent reference artifact.
                outer=json.loads(p.artifact(c['correction_sha']).read_text());candidate=json.loads(p.artifact(outer['artifact_sha']).read_text())
                layout=polyphony_layout(p,j)
                try:validate_reference_candidate(layout,candidate)
                except (ValueError,TypeError,KeyError):
                    # An incomplete independent reference remains repairable;
                    # never pin an invalid first reference permanently.
                    return hold(p,c,'Independent source-bound reference incomplete; review exact full score scope',reference_evidence(p,layout,draft,[outer['artifact_sha']]))
                reference=outer['artifact_sha']
                with tx(p.db):
                    p.owned(j,s,c['token']);p.db.execute('INSERT INTO acquired_reference VALUES(?,?,?)',(j,reference,c['correction_sha']))
                c={**c,'correction_sha':None}
            if reference is None:
                layout=polyphony_layout(p,j)
                return hold(p,c,'Independent source-bound reference required; agreement alone is insufficient',reference_evidence(p,layout,draft))
            return do_verify(p,c,reference)
        if s=='compile':return do_compile(p,c,self.root/'runtime'/'models',require_timing_review=True,**i)
        if s=='display':return do_display(p,c,**i)
        if s=='render':return do_render(p,c,self.root)
        if s=='audio_qa':return do_audio_qa(p,c,self.root)
        if s=='package':return do_package(p,c,self.root)
        if s=='stage_player':return stage_player(p,c,self.preview_client,self.playback_probe)
        if s=='publish':
            if not i.get('target_sha'):
                a=dependency(p,j,'stage_player');h=p.put_artifact(json.dumps(a,sort_keys=True).encode())
                return hold(p,c,'Private publication destination not yet configured',[h])
            return self.publisher.publish(p,c,json.loads(p.artifact(i['target_sha']).read_text()))
        if s=='live_verify':return self.publisher.live_verify(p,c)
        raise ValueError('Adapter is not enabled')
    def run_one(self,stages=None,*,job_ids=None):
        p=self.p;allowed={'source','rights','layout','transcribe','verify','compile','display','render','audio_qa','package'}
        if self.preview_client is not None and self.playback_probe is not None:allowed.add('stage_player')
        if self.publisher is not None:allowed.update(('publish','live_verify'))
        p.expire()
        c=p.claim(stages=allowed if stages is None else allowed&set(stages),lease_seconds=180,scheduled=True,job_ids=job_ids)
        if c is None:return None
        try:
            with heartbeat(p,c):self.dispatch(c)
        except Exception as exc:
            # Abandon only this exact lease. A stopped Python call does not
            # prove that its subprocess/provider/remote side effect is absent.
            with tx(p.db):
                r=p.stage(c['job'],c['stage'])
                if r['state']=='running' and r['token']==c['token']:
                    p.db.execute("UPDATE pipeline_stage SET state='reconcile' WHERE job=? AND stage=?",(c['job'],c['stage']))
                    p.event(c['job'],c['stage'],'adapter_error',type(exc).__name__)
            return {'job':c['job'],'stage':c['stage'],'state':p.stage(c['job'],c['stage'])['state'],'exception':type(exc).__name__}
        return {'job':c['job'],'stage':c['stage'],'state':p.stage(c['job'],c['stage'])['state']}
    def reconcile_render(self,job):
        r=self.p.stage(job,'render');require(r['state']=='reconcile','No interrupted render to reconcile')
        # The worker lock and exact native row are authoritative. Adopt a
        # complete candidate only; absence/failure still needs explicit repair.
        c={'job':job,'stage':'render','token':r['token'],'input_sha':r['input_sha']}
        return do_render(self.p,c,self.root,reconciled=True)

    def reconcile_publication(self,job,stage):
        require(stage in ('stage_player','publish','live_verify'),'Unexpected external stage')
        r=self.p.stage(job,stage);require(r['state']=='reconcile','No interrupted stage')
        c={'job':job,'stage':stage,'token':r['token'],'input_sha':r['input_sha']}
        if stage=='stage_player':
            require(self.preview_client is not None and self.playback_probe is not None,'Preview not enabled')
            return stage_player(self.p,c,self.preview_client,self.playback_probe,reconciled=True)
        require(self.publisher is not None,'Publication not enabled')
        if stage=='publish':
            i=get_inputs(self.p,job,stage)
            return self.publisher.publish(self.p,c,json.loads(self.p.artifact(i['target_sha']).read_text()),reconciled=True)
        return self.publisher.live_verify(self.p,c,reconciled=True)
