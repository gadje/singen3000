"""Read-only deployment readiness evaluator; never starts jobs or publishes.

A simulation can use explicit placeholders and exercise dependency ordering.
For real readiness every evidence receipt must be independently persisted and
bound to the exact plan and no placeholder, owner/rights inference or legacy
publish switch is accepted. This file is not a deployment command.
"""
from urllib.parse import urlsplit
from pipeline import digest,ishash,require

GATES={
 'native_profile':(),
 'authorized_source_queue':(),
 'private_existing_candidate':('native_profile',),
 'private_new_source_acceptance':('native_profile','authorized_source_queue'),
 'durable_scheduler_and_recovery':('authorized_source_queue',),
 'source_rights_and_budget':('authorized_source_queue',),
 'private_review_role_recovery':(),
 'protected_member_backend':(),
 'atomic_publication_and_rollback':('protected_member_backend','private_new_source_acceptance'),
 'practice_room_frontend':('protected_member_backend',),
 'exact_production_destination':('protected_member_backend',),
 'legacy_single_scheduler_switch':('durable_scheduler_and_recovery','atomic_publication_and_rollback','exact_production_destination'),
 'owner_cutover_approval':('private_existing_candidate','private_new_source_acceptance','source_rights_and_budget','private_review_role_recovery','practice_room_frontend','legacy_single_scheduler_switch'),
}

def origin(value,simulation):
    require(isinstance(value,str),'Missing explicit origin')
    u=urlsplit(value);require(u.scheme=='https' and u.hostname and not u.username and not u.password and not u.query and not u.fragment and u.path in ('','/'),'Invalid origin')
    host=u.hostname.lower()
    placeholder=host=='localhost' or host.endswith(('.invalid','.example','.test','.localhost')) or any(host==x or host.endswith('.'+x) for x in ('example.com','example.net','example.org'))
    require(simulation or not placeholder,'Placeholder origin cannot authorize production')
    return value.rstrip('/')


def evaluate(plan,receipts,locked_receipt_shas):
    require(set(plan)=={'format','mode','profile_sha','drive_config_sha','frontend_origin','backend_origin','publish_origin','monthly_micros','per_source_micros','allow_paid','allow_publish','allow_scheduler_switch'} and plan['format']=='ueben-cutover-plan-1','Unexpected plan fields')
    require(plan['mode'] in ('simulation','production_candidate'),'Invalid cutover mode');simulation=plan['mode']=='simulation'
    require(ishash(plan['profile_sha']) and ishash(plan['drive_config_sha']),'Exact immutable configuration identities required')
    front=origin(plan['frontend_origin'],simulation);backend=origin(plan['backend_origin'],simulation);publish=origin(plan['publish_origin'],simulation);require(front!=backend and front!=publish,'Protected backend cannot be the static public host')
    require(all(type(plan[k]) is bool for k in ('allow_paid','allow_publish','allow_scheduler_switch')),'Explicit effect scopes required')
    require(type(plan['monthly_micros']) is int and type(plan['per_source_micros']) is int and 0<=plan['per_source_micros']<=plan['monthly_micros'],'Invalid budget authorization bounds')
    require(plan['allow_paid']==(plan['per_source_micros']>0),'Payment route inconsistent with budget')
    require(not plan['allow_publish'] or plan['allow_scheduler_switch'],'Publishing needs explicit operator transition')
    require(isinstance(receipts,dict) and set(receipts)<=set(GATES) and isinstance(locked_receipt_shas,dict) and set(locked_receipt_shas)==set(receipts),'Unexpected or missing trusted receipt locks')
    plan_sha=digest(plan);valid=set()
    for gate,r in receipts.items():
        require(isinstance(r,dict) and set(r)=={'format','gate','plan_sha','evidence_sha','kind','passed'} and r['format']=='ueben-cutover-receipt-1' and r['gate']==gate and r['plan_sha']==plan_sha and ishash(r['evidence_sha']) and type(r['passed']) is bool and digest(r)==locked_receipt_shas[gate],'Untrusted or foreign cutover receipt')
        require(r['kind']==('placeholder' if simulation else 'verified'),'Placeholder receipt cannot authorize production')
        if r['passed']:valid.add(gate)
    complete=set();ready=[];blocked=[]
    for gate,deps in GATES.items():
        missing=sorted(set(deps)-complete)
        if not missing and gate in valid:complete.add(gate)
        elif not missing:ready.append(gate)
        else:blocked.append({'gate':gate,'dependencies':missing})
    all_complete=len(complete)==len(GATES)
    return {'format':'ueben-cutover-readiness-1','plan_sha':plan_sha,'simulation':simulation,'checks_completed':len(complete),'checks_total':len(GATES),'ready_for_work':ready,'blocked':blocked,'simulation_ready':simulation and all_complete,'production_ready':not simulation and all_complete and plan['allow_scheduler_switch'],'executed_effects':0}
