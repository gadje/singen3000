"""Inactive, code-only Fly entry point. Production requires independent exact
operator activation; no command or schedule is installed by this file.

The manifest is stable configuration/evidence digests only, not queue IDs or
secrets. Scope/environment lock is set by the actual transition operator only
after genuine owner approval and verified deployment/scheduler prerequisites.
"""
import json,os,signal,re,traceback,contextlib,datetime
from pathlib import Path
from pipeline import require,digest,ishash,Pipeline
from production_controller import run,authorize,install_budget
from budget_policy import fetch_policy
from worker import exclusive
from cutover_guard import evaluate

FIELDS={'format','plan','receipts','receipt_locks','plan_sha','deployment_sha','prior_scope_sha','prior_cost_sha'}
def parse_activation(raw,locked_sha):
    require(isinstance(raw,str) and 0<len(raw)<65536 and ishash(locked_sha),'Missing explicitly locked activation manifest')
    data=json.loads(raw);require(isinstance(data,dict) and set(data)==FIELDS and data['format']=='ueben-production-activation-1' and digest(data)==locked_sha,'Activation manifest changed')
    plan=data['plan'];report=evaluate(plan,data['receipts'],data['receipt_locks'])
    require(report['production_ready'] and not report['simulation'] and report['plan_sha']==data['plan_sha'] and ishash(data['deployment_sha']) and plan['allow_publish'] is True,'Actual independently verified production readiness required')
    if plan['allow_paid']:require(ishash(data['prior_scope_sha']) and ishash(data['prior_cost_sha']),'Previous trial cost must be reconciled')
    else:require(data['prior_scope_sha'] is None and data['prior_cost_sha'] is None,'No paid budget scope expected')
    return data

def boot(root=Path('/data')):
    os.umask(0o077)
    # Before touching the private mount, the exact operator scope must pass.
    a=parse_activation(os.environ.get('UEBEN_PRODUCTION_ACTIVATION',''),os.environ.get('UEBEN_PRODUCTION_ACTIVATION_SHA',''))
    require(os.environ.get('UEBEN_PRODUCTION_ENABLED')=='verified-cutover','Production scheduler activation not authorized')
    member=os.environ.get('UEBEN_HOSTED_MEMBER_SERVICES','');stage=os.environ.get('UEBEN_STAGE_SERVICES','');drive=os.environ.get('UEBEN_DRIVE_CONFIG','')
    require(not any(os.environ.get(k) for k in ('FLY_API_TOKEN','GITHUB_TOKEN','ANTHROPIC_API_KEY','UEBEN_PUBLISH_SECRET','UEBEN_REVISION_SECRET')),'Unrelated privileged credential in worker')
    authorize(a['plan'],a['receipts'],a['receipt_locks'],member,drive,locked_plan_sha=a['plan_sha'],locked_deployment_sha=a['deployment_sha'])
    require(root==Path('/data') and os.getuid()==0 and os.path.ismount(root) and not root.is_symlink(),'Expected exact encrypted Fly data mount')
    policy_required=os.environ.get('UEBEN_BUDGET_POLICY_ENDPOINT_ENABLED')=='1';override=None
    if policy_required:
        try:override=fetch_policy(stage,a['plan'],deployment_sha=a['deployment_sha'])
        except (ValueError,RuntimeError,OSError):override=None
    budget_only=os.environ.get('UEBEN_BUDGET_UPDATE_ONLY')=='1'
    if budget_only:require(policy_required and override is not None,'Exact approved budget policy required for update-only mode')
    if not a['plan']['allow_paid']:os.environ.pop('OPENAI_API_KEY',None)
    # An interrupted stage is recovered through the durable lease/intents.
    signal.alarm(4*3600+45*60)
    os.chown(root,10001,10001);os.chmod(root,0o700);os.setgroups([]);os.setgid(10001);os.setuid(10001)
    if budget_only:
        with exclusive(root/'pipeline-controller.lock'),contextlib.closing(Pipeline(root/'pipeline')) as p:
            current_month=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m');prior_reserved=p._api_spending(current_month,'0'*64)[0]
            month=install_budget(p,root,a['plan'],prior_scope_sha=a['prior_scope_sha'],locked_prior_cost_sha=a['prior_cost_sha'],budget_override=override,deployment_sha=a['deployment_sha'])
            row=p.db.execute('SELECT monthly_micros,default_score_micros FROM api_budget WHERE month=?',(month,)).fetchone()
            require(tuple(row)==(override[0]['monthly_micros'],override[0]['per_source_micros']),'Actual budget row differs')
            reserved=p._api_spending(month,'0'*64)[0];require(month==current_month and reserved==prior_reserved,'Budget-only change must retain existing reservations')
            return {'mode':'budget_update_only','month':month,'monthly_micros':row[0],'per_source_micros':row[1],'reserved_before_micros':prior_reserved,'reserved_micros':reserved,'policy_sha':override[1],'paid_calls':0}
    result=run(root,a['plan'],a['receipts'],a['receipt_locks'],member_raw=member,stage_raw=stage,drive_raw=drive,drive_identity_raw=os.environ.get('UEBEN_DRIVE_SERVICE_ACCOUNT',''),locked_plan_sha=a['plan_sha'],locked_deployment_sha=a['deployment_sha'],prior_scope_sha=a['prior_scope_sha'],locked_prior_cost_sha=a['prior_cost_sha'],limit=32,budget_override=override,budget_override_required=policy_required)
    return result
if __name__=='__main__':
    nonce=os.environ.get('UEBEN_PRODUCTION_FIRST_NONCE','')
    budget_nonce=os.environ.get('UEBEN_BUDGET_UPDATE_NONCE','')
    prefix='PRODUCTION_BUDGET_APPLIED '+budget_nonce+' ' if re.fullmatch('[a-f0-9]{40}',budget_nonce) else 'PRODUCTION_FIRST_TICK '+nonce+' ' if re.fullmatch('[a-f0-9]{40}',nonce) else 'PRODUCTION_TICK: '
    try:print(prefix+json.dumps(boot(),sort_keys=True),flush=True)
    except Exception as exc:
        if re.fullmatch('[a-f0-9]{40}',budget_nonce):
            frames=traceback.extract_tb(exc.__traceback__)[-5:];trace=','.join(f'{Path(f.filename).name}:{f.lineno}:{f.name}' for f in frames)
            print('PRODUCTION_BUDGET_FAILED '+budget_nonce+' '+type(exc).__name__+' '+trace,flush=True)
        elif re.fullmatch('[a-f0-9]{40}',nonce):
            # File basenames, line numbers and function names only; never
            # exception messages, paths, locals, credentials or score content.
            frames=traceback.extract_tb(exc.__traceback__)[-5:]
            trace=','.join(f'{Path(f.filename).name}:{f.lineno}:{f.name}' for f in frames)
            print('PRODUCTION_FIRST_TICK_FAILED '+nonce+' '+type(exc).__name__+' '+trace,flush=True)
        else:print('PRODUCTION_TICK_NOT_COMPLETED:',type(exc).__name__,flush=True)
        raise SystemExit(1) from None
