"""Independent owner-approved budget revisions for the existing paid ledger.

The protected-role cutover remains immutable. The private operator publishes
an exact hash-locked budget decision through the existing private worker role.
Revisions form an append-only CAS chain; no request/reservation/source is reset.
"""
import json,re,ssl,urllib.request,urllib.error,hashlib
from pipeline import require,ishash,digest,tx
ORIGIN='https://ueben3000-publish-staging.stirringjade16.chatgpt.site'
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
FIELDS={'format','base_plan_sha','deployment_sha','revision','previous_policy_sha','previous_monthly_micros','previous_per_source_micros','monthly_micros','per_source_micros','effective_month','approval_sha'}
def limits(monthly,score):
    require(type(monthly) is int and type(score) is int and 0<=score<=monthly<=100_000_000,'Invalid explicit budget limits')
    return monthly,score

def validate_policy(policy,plan,*,deployment_sha,locked_sha):
    require(isinstance(policy,dict) and set(policy)==FIELDS and policy['format']=='ueben-budget-policy-1','Unexpected budget policy fields')
    require(ishash(locked_sha) and digest(policy)==locked_sha and policy['base_plan_sha']==digest(plan) and policy['deployment_sha']==deployment_sha and ishash(deployment_sha) and plan['allow_paid'] is True,'Budget policy is not locked to existing authorized paid scope')
    require(ishash(policy['approval_sha']) and type(policy['revision']) is int and policy['revision']>=1 and (policy['previous_policy_sha'] is None if policy['revision']==1 else ishash(policy['previous_policy_sha'])),'Explicit owner approval and causal policy revision required')
    require(isinstance(policy['effective_month'],str) and re.fullmatch(r'[0-9]{4}-(0[1-9]|1[0-2])',policy['effective_month']),'Invalid policy effective month')
    limits(policy['previous_monthly_micros'],policy['previous_per_source_micros']);limits(policy['monthly_micros'],policy['per_source_micros'])
    return policy

def fetch_policy(stage_raw,plan,*,deployment_sha):
    from stage_services import parse
    cfg=parse(stage_raw);url=ORIGIN+'/worker-budget-policy'
    headers={'User-Agent':'Ueben3000BudgetPolicy/1.0','Accept':'application/json','Authorization':'Bearer '+cfg['review_worker'],'OAI-Sites-Authorization':'Bearer '+cfg['sites_dispatch']}
    op=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with op.open(urllib.request.Request(url,headers=headers,method='GET'),timeout=30) as r:
            require(r.status==200 and r.geturl()==url and 'no-store' in r.headers.get('Cache-Control',''),'Private budget transport unavailable')
            raw=r.read(4097);locked=r.headers.get('X-Budget-Policy-SHA256','');require(0<len(raw)<=4096 and hashlib.sha256(raw).hexdigest()==locked,'Private budget transport hash differs')
    except (urllib.error.HTTPError,urllib.error.URLError):raise RuntimeError('Private budget transport unavailable') from None
    policy=json.loads(raw);validate_policy(policy,plan,deployment_sha=deployment_sha,locked_sha=locked);return policy,locked

def install_revision(p,month,plan,policy,*,deployment_sha,locked_sha):
    policy=validate_policy(policy,plan,deployment_sha=deployment_sha,locked_sha=locked_sha)
    require(month>=policy['effective_month'],'Budget revision is not yet effective')
    base=limits(plan['monthly_micros'],plan['per_source_micros']);previous=limits(policy['previous_monthly_micros'],policy['previous_per_source_micros']);current=limits(policy['monthly_micros'],policy['per_source_micros'])
    # The caller holds the exclusive controller lock. Compare and swap the
    # budget row and append the exact policy in one transaction.
    with tx(p.db):
        p.db.execute('''CREATE TABLE IF NOT EXISTS api_budget_policy_history (revision INTEGER PRIMARY KEY,policy_sha TEXT NOT NULL UNIQUE,base_plan_sha TEXT NOT NULL,body TEXT NOT NULL,monthly_micros INTEGER NOT NULL,score_micros INTEGER NOT NULL)''')
        latest=p.db.execute('SELECT * FROM api_budget_policy_history ORDER BY revision DESC LIMIT 1').fetchone()
        if latest is not None:require(latest['base_plan_sha']==policy['base_plan_sha'],'Budget history scope differs')
        same=latest is not None and latest['policy_sha']==locked_sha
        if same:
            require(latest['revision']==policy['revision'] and json.loads(latest['body'])==policy and (latest['monthly_micros'],latest['score_micros'])==current,'Budget history changed')
        else:
            if latest is None:require(policy['revision']==1 and policy['previous_policy_sha'] is None and previous==base,'Budget revision does not follow original approved limits')
            else:require(policy['revision']==latest['revision']+1 and policy['previous_policy_sha']==latest['policy_sha'] and previous==(latest['monthly_micros'],latest['score_micros']),'Stale or nonsequential budget policy')
        row=p.db.execute('SELECT monthly_micros,default_score_micros FROM api_budget WHERE month=?',(month,)).fetchone()
        if row is None:
            p.db.execute('INSERT INTO api_budget VALUES(?,?,?)',(month,*current))
        else:
            old=tuple(row)
            if same:require(old==current,'Current month budget diverges from approved policy')
            else:
                require(old==previous,'Current month budget differs from authorized predecessor')
                change=p.db.execute('UPDATE api_budget SET monthly_micros=?,default_score_micros=? WHERE month=? AND monthly_micros=? AND default_score_micros=?',(*current,month,*previous));require(change.rowcount==1,'Budget row changed; reconcile')
        if not same:p.db.execute('INSERT INTO api_budget_policy_history VALUES(?,?,?,?,?,?)',(policy['revision'],locked_sha,policy['base_plan_sha'],json.dumps(policy,sort_keys=True,separators=(',',':')),*current))
    return current
