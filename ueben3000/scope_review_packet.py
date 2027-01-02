"""Encrypted review packet→exact paired scope proposal→review correction.

Metadata-only orchestration; no model, paid call, music generation or note
inference. It consumes only authenticated evidence already offered by the
private worker, complete independent source readings and independently
locked approval/assignment. Unresolved cells remain held with exact identity.
"""
import json
from pipeline import require,digest,ishash
from review_exchange import verify_evidence,correction_packet
from independent_scope import expected_scope,compare_readings,reviewed_initial_plan
from pipeline_intake import encoded

def inspect(review_id,packet):
    ev,objects=verify_evidence(review_id,packet);require(ev['stage']=='transcribe','Wrong review stage')
    requests=[]
    for h,raw in objects.items():
        if not raw.startswith(b'{'):continue
        try:value=json.loads(raw)
        except (ValueError,TypeError):continue
        if isinstance(value,dict) and value.get('format')=='ueben-independent-voice-scope-request-1':requests.append((h,value))
    require(len(requests)==1,'Expected one exact independent voice scope request')
    request_sha,request=requests[0]
    require(digest(request)==request_sha and request['layout_sha'] in objects and request['anchor_crop_sha'] in objects,'Scope request not bound to retained evidence')
    layout=json.loads(objects[request['layout_sha']]);require(digest(layout)==request['layout_sha'],'Exact source layout differs')
    cells=expected_scope(layout,request)
    # Exact original PDF OR every region needed to read the whole affected
    # staff, never reconstruct a missing musical passage from a draft.
    full_source=request['source_sha'] in objects
    missing=[] if full_source else sorted(set(request['all_system_crop_shas'])-objects.keys())
    tasks=[{'crop_sha':crop,'bar':bar,'parent':parent} for (bar,parent),crop in sorted(cells.items())]
    return {'format':'ueben-independent-scope-packet-1','review_id':review_id,
            'evidence_sha':packet['evidence_sha'],'input_sha':packet['input_sha'],'request_sha':request_sha,
            'source_sha':request['source_sha'],'layout_sha':request['layout_sha'],'full_source_present':full_source,
            'missing_crop_shas':missing,'cells':tasks,'previous_scope_sha':request.get('previous_scope_sha')},layout,request

def evaluate(review_id,packet,readings,locked_readings,*,approval=None,locked_approval=None):
    """Produce a correction only from exact independently reviewed metadata.

    Trusted caller, not the model or the request payload, supplies the hashes
    locked in an authenticated independent review journal.
    """
    info,layout,request=inspect(review_id,packet)
    if info['missing_crop_shas']:
        return {'state':'held_missing_source_regions','scope':info,'proposal':None,'correction':None}
    require(isinstance(readings,(list,tuple)) and len(readings)==2,'Require two independent source readings')
    proposal=compare_readings(layout,request,*readings,locked_readings)
    if proposal['issues']:return {'state':'held_exact_disagreement','scope':info,'proposal':proposal,'correction':None}
    if info['previous_scope_sha'] is not None:
        # The existing monotonic extension gate additionally needs the
        # exact prior scope and independently reviewed expanded crop draft.
        return {'state':'held_reviewed_extension_required','scope':info,'proposal':proposal,'correction':None}
    if approval is None:return {'state':'held_assignment_review','scope':info,'proposal':proposal,'correction':None}
    require(ishash(locked_approval),'Independent assignment review lock required')
    plan=reviewed_initial_plan(layout,request,proposal,approval,digest(proposal),locked_approval)
    return {'state':'ready_exact_scope_correction','scope':info,'proposal':proposal,'correction':correction_packet(review_id,packet['evidence_sha'],packet['input_sha'],encoded(plan))}
