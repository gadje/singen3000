"""Private staging: generate persistent history recipient; export public key only."""
import os,hashlib,signal
from pathlib import Path
from history_bootstrap import keypair
ROOT=Path('/data');UID=GID=10001
os.umask(0o077);signal.alarm(300)
if not os.path.ismount(ROOT) or ROOT.is_symlink() or os.getuid()!=0:raise RuntimeError('Expected private staging volume')
os.chown(ROOT,UID,GID);os.chmod(ROOT,0o700);os.setgroups([]);os.setgid(GID);os.setuid(UID)
dir=ROOT/'history-bootstrap-private';_,public=keypair(dir);dest=dir/'history-bootstrap-public.pem'
if dest.exists():
 if dest.read_bytes()!=public or dest.is_symlink():raise RuntimeError('Existing public key does not match recipient')
else:
 with dest.open('xb') as f:f.write(public);f.flush();os.fsync(f.fileno())
print('HISTORY_PUBLIC_KEY_READY:',len(public),hashlib.sha256(public).hexdigest(),flush=True)
# Keep alive briefly for private Fly SFTP; orchestrator stops the machine.
signal.pause()
