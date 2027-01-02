"""One bounded production controller, inactive without exact cutover authority.

The operator must pass independently locked real receipts, not self-generated
receipts or placeholders. This module has no scheduler or main entrypoint;
provisioning credentials does not activate it. All effects share the existing
exclusive durable controller lock. Private work can continue on independent
jobs when an acquisition, review, publication or budget is held.
"""
import contextlib,datetime,json,os,sqlite3,tempfile
from collections import Counter
from pathlib import Path
from pipeline import Pipeline,require,ishash,digest
from pipeline_compile import native_profile
from pipeline_intake import source_manifest,encoded
from pipeline_notation import dependency
from pipeline_runner import Runner,get_inputs,set_stage_inputs
from hosted_services import activate_member_scope
from drive_intake import connect,config,fingerprint
from drive_identity import DriveIdentity
from drive_source import DriveReader
from drive_authorized_inventory import refresh
from ingress_controller import run_locked
from upload_intake_client import UploadIntake,validate
from stage_services import parse
from stage_executor import tick
from review_client import Relay
from preview_client import PreviewClient
from preview_browser import probe
from pipeline_publish import LiveReader,Publisher
from source_register_client import SourceRegistrar
from publish_revision import RevisionPublisher
from member_visibility_client import VisibilityClient,MemberReadback,advance,_schema
from gpt_provider import OpenAIProvider
from budget_bridge import adopt,snapshot_external
from budget_policy import install_revision
from worker import exclusive


def authorize(plan,receipts,locks,member_raw,drive_raw,*,locked_plan_sha,locked_deployment_sha):
    scope=activate_member_scope(member_raw,plan,receipts,locks,locked_plan_sha=locked_plan_sha,locked_deployment_sha=locked_deployment_sha)
    require(plan['profile_sha']==digest(native_profile()) and plan['drive_config_sha']==fingerprint(config(drive_raw)), 'Actual native profile or approved Drive config differs')
    require(os.environ.get('UEBEN_PUBLISH_ORIGIN')==scope.backend,'Explicit exact destination not configured')
    return scope


def install_budget(p,root,plan,*,prior_scope_sha,locked_prior_cost_sha,budget_override=None,deployment_sha=None):
    # The known private source acceptance ledger must be reconciled before any
    # paid provider can start. Do not silently drop prior costs on cutover.
    if not plan['allow_paid']:return None
    require(ishash(prior_scope_sha) and ishash(locked_prior_cost_sha),'Prior trial cost lock required')
    receipt=snapshot_external(Path(root)/'novel-source-acceptance'/'ledger',prior_scope_sha)
    adopt(p,receipt,locked_sha=locked_prior_cost_sha)
    month=datetime.datetime.now(datetime.timezone.utc).strftime('%Y-%m')
    if budget_override is not None:
        policy,lock=budget_override;install_revision(p,month,plan,policy,deployment_sha=deployment_sha,locked_sha=lock);return month
    row=p.db.execute('SELECT monthly_micros,default_score_micros FROM api_budget WHERE month=?',(month,)).fetchone()
    limits=(plan['monthly_micros'],plan['per_source_micros'])
    require(row is None or tuple(row)==limits,'Existing approved budget differs; reconcile rather than overwrite')
    if row is None:p.set_budget(month,*limits)
    return month


def prepare_budget_policy(p,root,plan,*,prior_scope_sha,locked_prior_cost_sha,budget_override=None,budget_override_required=False,deployment_sha=None):
    """An accounting failure disables only paid routes and remains visible."""
    try:
        require(not budget_override_required or budget_override is not None,'Approved budget policy transport unavailable')
        month=install_budget(p,root,plan,prior_scope_sha=prior_scope_sha,locked_prior_cost_sha=locked_prior_cost_sha,budget_override=budget_override,deployment_sha=deployment_sha)
        effective=plan if budget_override is None else {**plan,'monthly_micros':budget_override[0]['monthly_micros'],'per_source_micros':budget_override[0]['per_source_micros'],'allow_paid':budget_override[0]['per_source_micros']>0}
        status='disabled' if month is None or not effective['allow_paid'] else 'ready' if os.environ.get('OPENAI_API_KEY') else 'provider_unavailable'
        return month,effective,status
    except (ValueError,RuntimeError,OSError,sqlite3.Error):
        # Never charge against a reset/missing historical debit. Keep verified
        # reuse, independent rendering and exact publication available.
        return None,{**plan,'allow_paid':False},'held'


def provider_factory(plan):
    def factory(p,c):
        if not plan['allow_paid'] or not os.environ.get('OPENAI_API_KEY'):return None
        try:p.require_paid_rights(c['job'])
        except ValueError:return None
        api=OpenAIProvider(allow_remote=True,budget_usd=plan['per_source_micros']/1_000_000,max_calls=80,max_output_tokens=8192)
        api.bind_pipeline(p,c);api.start_journal(Path(tempfile.mkdtemp(prefix='provider-',dir=p.root))/'journal')
        return api
    return factory


def exact_filename(p,job,drive_db,scope):
    _,m=source_manifest(p,job);o=m['origin'];source=m['source_sha']
    if o['provider']=='upload':
        rows=p.db.execute('SELECT * FROM member_upload_intakes WHERE job_id=? AND source_sha=? AND receipt_sha=? AND origin=?',(job,source,o['version'],scope.backend)).fetchall()
        require(len(rows)==1 and rows[0]['state']=='admitted','Exact uploaded filename not reconciled')
        r=validate(json.loads(rows[0]['receipt_json']));require(r['source_sha']==source and r['receipt_sha']==o['version'],'Uploaded source identity differs')
        name=r['filename']
    elif o['provider']=='drive':
        row=drive_db.execute('SELECT filename,score_sha256 FROM drive_candidates WHERE file_id=?',(o['locator'],)).fetchone()
        require(row is not None and row[1]==source,'Exact Drive filename and source not reconciled')
        name=row[0]
    else:
        # Do not infer the original filename from a title or a library ID.
        raise ValueError('Exact reviewed library publication target required')
    require(isinstance(name,str) and 5<=len(name)<=200 and name.lower().endswith('.pdf') and not any(ord(c)<32 or c in '/\\' for c in name),'Invalid exact private filename')
    return name


def prepare_targets(p,drive_db,scope,client,*,limit=16):
    """Independent exact-source rights and approved-member slot; no transfer.

    If the canonical generation has advanced separately, the publisher's CAS
    rejects the stale candidate. A previously withdrawn slot stays withdrawn.
    A transient missing target never blocks other admitted jobs.
    """
    ready=[];counts=Counter()
    rows=p.db.execute("SELECT j.id,j.source_sha FROM pipeline_jobs j JOIN pipeline_stage s ON s.job=j.id AND s.stage='publish' AND s.state='pending' JOIN pipeline_stage t ON t.job=j.id AND t.stage='stage_player' AND t.state='done' ORDER BY j.priority,j.created,j.id").fetchall()
    for r in rows:
        if len(ready)>=limit:break
        j,source=r['id'],r['source_sha']
        try:
            # Never race another revision awaiting member visibility.
            _schema(p)
            pending=p.db.execute("SELECT 1 FROM pipeline_jobs q JOIN pipeline_stage k ON k.job=q.id AND k.stage='publish' AND k.state IN ('running','reconcile','done') LEFT JOIN member_visibility_intents m ON m.job=q.id WHERE q.source_sha=? AND q.id!=? AND (m.state IS NULL OR m.state IN ('prepared','approved','failure')) LIMIT 1",(source,j)).fetchone()
            require(pending is None,'Prior canonical revision awaiting reconciliation')
            rights=dependency(p,j,'rights')
            if not rights['distribution_permission']:
                counts['private_only']+=1;continue
            pkg=dependency(p,j,'package');preview=dependency(p,j,'stage_player');package=pkg['assets']['manifest.json']
            require(pkg['source_sha']==rights['source_sha']==source and preview['readback']['source']==source and preview['readback']['package']==package and preview['package_sha']==digest(pkg),'Exact preview/package differs')
            old=get_inputs(p,j,'publish').get('target_sha')
            if old:
                target=json.loads(p.artifact(old).read_text());require(target['source']==source and target['package']==package and target['destination']==scope.backend,'Existing target differs')
            else:
                prior=client.status(source);require(prior is None or prior['enabled'],'Withdrawn member source requires independent recovery')
                require(prior is None or prior['package']!=package,'Exact package already visible; reconcile instead of publishing')
                name=exact_filename(p,j,drive_db,scope)
                target={'format':'ueben-publication-target-1','source':source,'package':package,'destination':scope.backend,'previous':prior['package'] if prior else None,'filename':name}
                set_stage_inputs(p,j,'publish',{'target_sha':p.put_artifact(encoded(target))})
            ready.append(j)
        except (ValueError,RuntimeError,OSError,KeyError):counts['target_held']+=1
    return ready,dict(counts)


def publication_tick(p,runner,drive_db,scope,client,reader,*,limit=8):
    result=Counter();_schema(p);p.expire()
    # Reconcile interrupted publication and live-readback stages before new
    # effects. The exact previously locked intent is the only permitted retry.
    rows=p.db.execute("SELECT job,stage FROM pipeline_stage WHERE state='reconcile' AND stage IN ('publish','live_verify') ORDER BY job,stage LIMIT ?",(limit,)).fetchall()
    for row in rows:
        try:runner.reconcile_publication(row['job'],row['stage']);result['reconciled']+=1
        except Exception:result['reconciliation_pending']+=1
    ready,counts=prepare_targets(p,drive_db,scope,client,limit=limit);result.update(counts)
    for _ in range(limit-len(rows)):
        step=runner.run_one({'live_verify','publish'},job_ids=ready)
        # An independently pending live verification may be a prior tick's
        # publish; it need not appear in newly prepared publication targets.
        if step is None:step=runner.run_one({'live_verify'})
        if step is None:break
        result[step['state']]+=1
    # Prior approved slot is unchanged until exact canonical readback passes.
    candidates=p.db.execute("SELECT j.id FROM pipeline_jobs j JOIN pipeline_stage s ON s.job=j.id AND s.stage='live_verify' AND s.state='done' LEFT JOIN member_visibility_intents m ON m.job=j.id WHERE m.state IS NULL OR m.state IN ('prepared','approved','failure') ORDER BY j.priority,j.created,j.id LIMIT ?",(limit,)).fetchall()
    for row in candidates:
        try:result['member_'+advance(p,row['id'],client,reader)['state']]+=1
        except Exception:result['member_reconciliation_pending']+=1
    return dict(result)


def run(root,plan,receipts,locks,*,member_raw,stage_raw,drive_raw,drive_identity_raw,locked_plan_sha,locked_deployment_sha,prior_scope_sha=None,locked_prior_cost_sha=None,limit=16,budget_override=None,budget_override_required=False):
    """Exact approved plan only. Stable service roles, not mutable queue IDs.

    The runtime's private-mounted configuration and owner approval receipts
    are provided by the cutover operator. This module does not provision them.
    """
    scope=authorize(plan,receipts,locks,member_raw,drive_raw,locked_plan_sha=locked_plan_sha,locked_deployment_sha=locked_deployment_sha)
    cfg=parse(stage_raw);root=Path(root);require(root.is_dir() and not root.is_symlink() and type(limit) is int and 1<=limit<=32,'Bounded private controller scope required')
    key=root/'review-worker-private'/'history-bootstrap-private.pem';require(key.is_file() and not key.is_symlink() and key.stat().st_mode&0o077==0,'Persistent worker review recipient missing')
    pem=key.read_bytes();require(pem.startswith(b'-----BEGIN PRIVATE KEY-----'),'Unexpected private key')
    with exclusive(root/'pipeline-controller.lock'),contextlib.closing(Pipeline(root/'pipeline')) as p,contextlib.closing(connect(root/'drive-intake')) as d,contextlib.ExitStack() as exits:
        month,effective_plan,budget_status=prepare_budget_policy(p,root,plan,prior_scope_sha=prior_scope_sha,locked_prior_cost_sha=locked_prior_cost_sha,budget_override=budget_override,budget_override_required=budget_override_required,deployment_sha=locked_deployment_sha)
        drive=None;upload=UploadIntake(scope.backend,scope.token('upload_intake'))
        try:
            identity=exits.enter_context(contextlib.closing(DriveIdentity(drive_identity_raw)))
            drive=DriveReader(identity.token);refresh(d,config(drive_raw),drive);metadata='checked'
        except (ValueError,RuntimeError,OSError,ImportError,sqlite3.Error):metadata='unavailable'
        # A stale metadata listing cannot admit new Drive sources; upload
        # and already admitted stages remain independent.
        ingress=run_locked(p,d,drive_raw,drive,upload,plan['profile_sha'],allow_acquire=True,drive_ready=metadata=='checked')
        relay=Relay(cfg['origin'],cfg['review_worker'],platform_token=cfg['sites_dispatch'])
        preview=PreviewClient(cfg['origin'],cfg['preview_write'],cfg['preview_read'],platform_token=cfg['sites_dispatch'])
        visibility=VisibilityClient(scope.backend,scope.token('member_approval'),hosted_scope=scope)
        member_read=MemberReadback(scope.backend,scope.frontend,hosted_scope=scope)
        publisher=Publisher(scope.backend,scope.token('publish'),SourceRegistrar(scope.backend,scope.token('source_register')),LiveReader(scope.backend,hosted_scope=scope),revision_client=RevisionPublisher(scope.backend,scope.token('revision')),enabled=True)
        runner=Runner(p,root,provider_factory=provider_factory(effective_plan),preview_client=preview,playback_probe=probe,publisher=publisher)
        private=tick(p,runner,relay,cfg['dot_review_public_pem'].encode(),pem,limit=limit)
        publish=publication_tick(p,runner,d,scope,visibility,member_read,limit=min(8,limit))
        budget=None if month is None else p._api_spending(month,'0'*64)[0]
        return {'metadata':metadata,'ingress':ingress,'private':private,'publication':publish,'monthly_reserved_micros':budget,'budget_status':budget_status}
