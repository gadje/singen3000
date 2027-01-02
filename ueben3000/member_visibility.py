"""Read-only exact publication→member visibility proof adapter.

No source rights inference, credentials, actual approval request or live
side effects. Production caller must separately possess authorized stable
member-approval service scope; an inactive synthetic endpoint tests the CAS.
"""
import json
from urllib.parse import urlsplit
from pipeline import require,ishash,digest,GATES
from pipeline_notation import dependency

CONTROLS={'decode_all_stems','play_pause','seek','loop','tempo','mixer','metronome','lock'}
def _origin(value,local):
    require(isinstance(value,str),'Missing backend origin');u=urlsplit(value);require( not u.username and not u.password and not u.query and not u.fragment and u.path in ('','/') and
        bool(u.hostname) and (u.scheme=='https' or local is True and u.scheme=='http' and u.hostname in ('localhost','127.0.0.1')),'Invalid exact member backend origin')
    return value.rstrip('/')
def _stage_sha(p,job,stage):
    row=p.stage(job,stage);require(row['state']=='done','Required stage not complete')
    r=json.loads(row['receipt']);require(digest(r)==row['receipt_sha'] and r['job']==job and r['stage']==stage and set(r['checks'])==GATES[stage] and all(x is True for x in r['checks'].values()),'Incomplete exact verification receipt')
    return r['artifact_sha']

def build_proof(p,job,destination,previous_proof,*,local_test=False):
    """Only permit exact distribution-authorized, privately staged and already
    live-verified immutable package. Primitive previous proof is an expected
    CAS value, not authority to replace anything; backend proves its state.
    """
    destination=_origin(destination,local_test)
    require(ishash(job) and (previous_proof is None or ishash(previous_proof)),'Invalid member proof scope')
    row=p.db.execute('SELECT source_sha FROM pipeline_jobs WHERE id=?',(job,)).fetchone();require(row is not None,'Missing assessed job');source=row['source_sha']
    rights=dependency(p,job,'rights');pkg=dependency(p,job,'package');preview=dependency(p,job,'stage_player');published=dependency(p,job,'publish');live=dependency(p,job,'live_verify')
    rights_sha=_stage_sha(p,job,'rights')
    require(rights['format']=='ueben-rights-1' and rights['source_sha']==source and rights['distribution_permission'] is True and rights['private_render_permission'] is True,'Exact independent distribution permission missing')
    # Read the independent rights receipt and prove it is already bound to this
    # job. No attach_rights mutation or new owner approval is inferred here.
    trusted=p.db.execute('SELECT rights_sha FROM pipeline_rights WHERE job=?',(job,)).fetchone()
    require(trusted is not None and trusted['rights_sha']==rights_sha,'Rights receipt not independently bound')
    evidence=json.loads(p.artifact(rights['permission_evidence_sha']).read_text())
    require(evidence=={'format':'ueben-permission-evidence-1','source_sha':source,'private_render_permission':rights['private_render_permission'],'allow_remote_transcription':rights['allow_remote_transcription'],'distribution_permission':True},'Permission evidence differs')
    require(pkg['format']=='ueben-pipeline-package-1' and pkg['source_sha']==source,'Wrong packaged source')
    package=pkg['assets']['manifest.json'];require(ishash(package),'Missing exact package digest')
    manifest=json.loads(p.artifact(package).read_text());require(manifest['format']=='UEBEN-SPLIT-1' and manifest['metadata']['sha256']==source,'Exact package manifest differs')
    require(preview['format']=='ueben-pipeline-stage-player-1' and preview['package_sha']==digest(pkg),'Private preview package differs')
    pre=preview['readback'];ctrl=preview['controls'];pre_origin=_origin(pre['origin'],local_test)
    require(pre_origin!=destination and pre['format']=='ueben-preview-readback-1' and pre['source']==source and pre['package']==package and pre['audio']==manifest['audio'] and pre['access_isolated'] is True,'Private preview scope differs')
    require(ctrl=={'format':'ueben-preview-controls-1','origin':pre['origin'],'source':source,'package':package,'controls':{k:True for k in CONTROLS}},'Preview controls receipt differs')
    require(published['format']=='ueben-pipeline-publication-1' and published['package_sha']==digest(pkg),'Publication package differs')
    intent=json.loads(p.artifact(published['intent_sha']).read_text())
    require(intent['format']=='ueben-publication-intent-1' and intent['source']==source and intent['package']==package and intent['origin']==destination,'Exact publication intent differs')
    expected={'ok':True,'state':'Published','sha256':source,'payload_sha256':package} if intent['previous'] is None else {'ok':True,'state':'published','source':source,'previous':intent['previous'],'candidate':package,'revision':intent['revision']}
    require(published['receipt']==expected,'Publication receipt differs')
    require(live['format']=='ueben-pipeline-live-verify-1' and live['publication_sha']==digest(published) and live['readback']=={'format':'ueben-live-readback-1','origin':destination,'source':source,'package':package,'audio':manifest['audio'],'private_access':True},'Live verification source or immutable bytes differ')
    return {'format':'ueben-member-visibility-proof-1','source':source,'package':package,'rights_sha':rights_sha,
            'stage_player_sha':_stage_sha(p,job,'stage_player'),'publication_sha':_stage_sha(p,job,'publish'),
            'readback_sha':_stage_sha(p,job,'live_verify'),'origin':destination,'previous_proof':previous_proof,'distribution_permission':True}
