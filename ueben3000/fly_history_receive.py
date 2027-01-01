"""One-time private history import on existing encrypted Fly staging volume.
No score downloads, paid API, rendering, publication, or production cutover.
"""
import json,os,signal
from pathlib import Path
from history_bootstrap import BootstrapRelay,receive_pending,keypair
from drive_intake import config,connect,bootstrapped_history,plan,apply
from pipeline import require,ishash
from stage_services import parse
ROOT=Path('/data');UID=GID=10001

def services(raw):
    require(isinstance(raw,str) and 0<len(raw)<16384,'Missing bounded stable stage service configuration')
    s=json.loads(raw);require(isinstance(s,dict) and set(s)=={'format','origin','sites_dispatch','history_receiver'} and s['format']=='ueben-history-stage-services-1' and s['origin']=='https://ueben3000-publish-staging.stirringjade16.chatgpt.site' and ishash(s['history_receiver']) and isinstance(s['sites_dispatch'],str) and 0<len(s['sites_dispatch'])<4096 and not any(c.isspace() for c in s['sites_dispatch']),'Invalid private stage services');return s

def main():
    os.umask(0o077);signal.alarm(300)
    require(os.path.ismount(ROOT) and not ROOT.is_symlink() and os.getuid()==0,'Expected existing private staging volume')
    raw_config=os.environ.get('UEBEN_DRIVE_CONFIG','');cfg=config(raw_config);s=parse(os.environ.get('UEBEN_STAGE_SERVICES',''))
    os.chown(ROOT,UID,GID);os.chmod(ROOT,0o700);os.setgroups([]);os.setgid(GID);os.setuid(UID)
    keys=ROOT/'history-bootstrap-private';p=keys/'history-bootstrap-private.pem';require(p.is_file() and not p.is_symlink(),'Existing authenticated recipient required')
    key,pub=keypair(keys)
    import hashlib
    require(hashlib.sha256(pub).hexdigest()=='4188aad00a6cfea340caec6195508fbd3052b94ddf12a362991c4d7dcc507165','Fly recipient key differs')
    relay=BootstrapRelay(s['origin'],s['history_receiver'],platform_token=s['sites_dispatch']);root=ROOT/'drive-intake'
    proof=receive_pending(root,relay,raw_config,key.read_bytes());print('HISTORY_IMPORT_VERIFIED:',proof['envelope_sha'],flush=True)
    # Metadata refresh preserves imported history and never downloads a score.
    db=connect(root)
    try:
        history=bootstrapped_history(db,cfg);rows,n=plan(cfg,history);counts=apply(db,rows)
        print('DRIVE_METADATA_REFRESH_VERIFIED:',n,'folders;',sum(counts.values()),'PDF records; no score download or job launch',flush=True)
    finally:db.close()
    # A distinct persistent worker review key is created on Fly. Only its
    # public half is exported by the orchestrator (never the private key).
    review_root=ROOT/'review-worker-private';_,review_public=keypair(review_root);dest=review_root/'review-worker-public.pem'
    if dest.exists():require(dest.is_file() and not dest.is_symlink() and dest.read_bytes()==review_public,'Review recipient key mismatch')
    else:
        with dest.open('xb') as f:f.write(review_public);f.flush();os.fsync(f.fileno())
    print('REVIEW_WORKER_PUBLIC_KEY_READY:',len(review_public),hashlib.sha256(review_public).hexdigest(),flush=True)
    signal.pause()
if __name__=='__main__':main()
