"""Private, append-only checkpoints for paid notation requests.

Do not put these in Git or public artifacts. A reservation is durable before
a generation request is sent. Ambiguous requests remain charged at their
reservation until a human reconciles billing. No automatic replay.
"""
from pathlib import Path
import json,os,uuid

def write_event(directory,name,value):
    directory=Path(directory)
    if not directory.is_dir() or directory.is_symlink():raise ValueError('Unsafe checkpoint directory')
    dest=directory/name
    if dest.exists() or dest.is_symlink():raise ValueError('Existing private checkpoint; do not overwrite or replay')
    raw=(json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False)+'\n').encode()
    if len(raw)>16*1024*1024:raise ValueError('Checkpoint too large')
    tmp=directory/('.event-'+uuid.uuid4().hex)
    try:
        fd=os.open(tmp,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        with os.fdopen(fd,'wb') as f:f.write(raw);f.flush();os.fsync(f.fileno())
        # Atomic exclusive publish: do not replace an existing journal entry.
        os.link(tmp,dest);tmp.unlink()
        fd=os.open(directory,os.O_RDONLY|os.O_DIRECTORY)
        try:os.fsync(fd)
        finally:os.close(fd)
    finally:
        if tmp.exists():tmp.unlink()

def make_directory(path):
    path=Path(path);path.mkdir(mode=0o700,parents=False,exist_ok=False);return path
