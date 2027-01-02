"""One bounded private ingress pass, before scheduled stages.

No new production entrypoint, provider, publication or credentials. The caller
supplies independently verified source clients and private volume. Existing
published-refresh jobs already registered in the same ledger reserve capacity;
authorized queued member uploads precede eligible new Drive downloads. Actual
scheduled stage claims are still the independent durable quota fence.
"""
from pathlib import Path
from pipeline import require,ishash
from scheduled_intake import available_slots,tick as drive_tick
from upload_intake_client import process as upload_tick
from worker import exclusive

SOURCE_ERRORS=(ValueError,RuntimeError,OSError)

def run(root,p,drive_db,drive_config,drive_reader,upload_reader,profile,*,allow_acquire=False):
    """Use exactly the same controller lock as the stage worker.

    Do not log filenames, locators, secrets or exception strings. Independent
    existing jobs may resume if an ingress source is unavailable. If upload
    priority is unknown, defer *new* Drive intake until the upload queue can be
    read; do not silently bypass the oldest-priority route.
    """
    root=Path(root)
    require(root.is_dir() and not root.is_symlink() and ishash(profile) and type(allow_acquire) is bool,
            'Invalid private controller scope')
    with exclusive(root/'pipeline-controller.lock'):
        return run_locked(p,drive_db,drive_config,drive_reader,upload_reader,profile,allow_acquire=allow_acquire)

def run_locked(p,drive_db,drive_config,drive_reader,upload_reader,profile,*,allow_acquire=False,drive_ready=True):
    """Caller already holds pipeline-controller.lock for the entire tick."""
    require(ishash(profile) and type(allow_acquire) is bool and type(drive_ready) is bool,'Invalid controller scope')
    slots=available_slots(p)
    result={'mode':'explicit_private_acquisition' if allow_acquire else 'read_only_plan',
            'slots_at_start':slots,'upload':None,'drive':None,'upload_status':'pending',
            'drive_status':'pending','existing_stages_may_continue':True}
    try:
        u=upload_tick(p,upload_reader,profile,allow_acquire=allow_acquire,limit=slots)
        require(type(u['planned']) is int and 0<=u['planned']<=slots,'Upload slot scope differs')
        result['upload']=u;result['upload_status']='checked'
    except SOURCE_ERRORS as exc:
        result['upload_status']='unavailable:'+type(exc).__name__
        result['drive_status']='deferred_unknown_upload_priority'
        return result
    # A failed/held attempt counts against this pass's download budget,
    # even if no job committed. Later passes can resume independent work.
    # Read-only plans subtract the selected upload slots even without
    # ledger mutations; real runs also re-read actual durable capacity.
    if not drive_ready:
        result['drive_status']='deferred_stale_metadata'
        return result
    remaining=min(slots-u['planned'],available_slots(p))
    try:
        d=drive_tick(p,drive_db,drive_config,drive_reader,profile,
                     allow_acquire=allow_acquire,limit=remaining)
        require(type(d['planned']) is int and 0<=d['planned']<=remaining,'Drive slot scope differs')
        result['drive']=d;result['drive_status']='checked'
    except SOURCE_ERRORS as exc:
        result['drive_status']='unavailable:'+type(exc).__name__
    return result
