"""Private metadata-only Drive proof; no download, render, API model or publish.

Run once on the exact staging volume after the owner has provisioned a
dedicated, folder-shared Viewer service account. No new or changed IDs in
secrets. Only aggregate counts in stdout.
"""
import contextlib,os,signal,json
from pathlib import Path
from drive_identity import DriveIdentity
from drive_source import DriveReader
from drive_intake import config,connect,bootstrapped_history,apply
from drive_preview import inventory as public_inventory,classify
from drive_authorized_inventory import inventory,prove_mapping,mapped_permissions,refresh
from pipeline import require
from worker import exclusive

def probe(db,cfg,reader):
    if mapped_permissions(db,cfg) is not None:
        n,counts=refresh(db,cfg,reader)
    else:
        history=bootstrapped_history(db,cfg)
        previous,n1=public_inventory(cfg['folder_id'])
        official,n=inventory(reader,cfg['folder_id'])
        require(n==n1,'Folder tree differs; reconcile before ownership mapping')
        proof=prove_mapping(db,cfg,previous,official)
        counts=apply(db,classify(official,set(proof['permission_ids']),history,True))
    return {'folders':n,'pdf_records':sum(counts.values()),'downloaded_scores':0,'queued_scores':0}

def main():
    os.umask(0o077);signal.alarm(300);root=Path('/data')
    require(os.getuid()==0 and os.path.ismount(root) and not root.is_symlink(),'Expected exact private staged volume')
    cfg=config(os.environ.get('UEBEN_DRIVE_CONFIG',''))
    raw=os.environ.get('UEBEN_DRIVE_SERVICE_ACCOUNT','')
    os.chown(root,10001,10001);os.chmod(root,0o700);os.setgroups([]);os.setgid(10001);os.setuid(10001)
    with exclusive(root/'pipeline-controller.lock'),contextlib.closing(connect(root/'drive-intake')) as db,contextlib.closing(DriveIdentity(raw)) as identity:
        result=probe(db,cfg,DriveReader(identity.token))
    print('DRIVE_AUTHORIZED_METADATA_PROOF:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'),json.dumps(result,sort_keys=True),flush=True)

if __name__=='__main__':
    try:main()
    except Exception as exc:
        print('DRIVE_AUTHORIZED_METADATA_FAILED:'+os.environ.get('UEBEN_TEST_RUN_NONCE','local'),type(exc).__name__,flush=True)
        raise SystemExit(1) from None
