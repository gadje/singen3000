"""Read-only aggregate prior-trial cost audit; no provider, scores, or writes."""
import datetime,json,os,re
from pathlib import Path
from budget_bridge import snapshot_external,summarize
from pipeline import require,digest
from worker import exclusive

def audit(root,month):
    # Exact known isolated private acceptance volume path. No score, evidence,
    # request keys, source IDs or response hashes returned from the guest.
    scope=digest({'format':'ueben-prior-ledger-scope-1','application':'ueben3000-renderer','volume':'vol_v3907wmeo823lmxv','ledger':'novel-source-acceptance/ledger'})
    with exclusive(root/'pipeline-controller.lock'):
        receipt=snapshot_external(root/'novel-source-acceptance'/'ledger',scope)
        return {'scope_sha':scope,**summarize(receipt,month)}
def main():
    root=Path('/data');nonce=os.environ.get('UEBEN_BUDGET_AUDIT_NONCE','')
    require(re.fullmatch('[a-f0-9]{40}',nonce) and os.path.ismount(root) and not root.is_symlink(),'Expected exact private mount and audit nonce')
    require(not any(os.environ.get(k) for k in ('OPENAI_API_KEY','ANTHROPIC_API_KEY','FLY_API_TOKEN','GITHUB_TOKEN')),'No paid or admin credentials in read-only audit')
    month=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m')
    print('PRIOR_BUDGET_AUDIT '+nonce+' '+json.dumps(audit(root,month),sort_keys=True),flush=True)
if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('PRIOR_BUDGET_AUDIT_FAILED:',type(exc).__name__,flush=True);raise SystemExit(1) from None
