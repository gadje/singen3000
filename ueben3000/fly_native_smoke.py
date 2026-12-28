"""One bounded native-profile test on the existing private encrypted volume.

No scores, paid API, downloads, public service, production queue or publishing.
"""
import contextlib
import fcntl
import json
import os
from pathlib import Path
import signal
import sqlite3
import subprocess
import sys
import time

ROOT=Path('/data')
APP=Path('/app')
UID=GID=10001

def need(ok,message):
    if not ok: raise RuntimeError(message)

def count_jobs():
    p=ROOT/'queue.sqlite3'
    need(p.is_file() and not p.is_symlink(),'Expected existing private staging queue')
    with contextlib.closing(sqlite3.connect(p.as_uri()+'?mode=ro',uri=True)) as db:
        return db.execute('SELECT COUNT(*) FROM jobs').fetchone()[0]

def main():
    os.umask(0o077); signal.alarm(900)
    need(os.getuid()==0 and os.path.ismount(ROOT) and not ROOT.is_symlink(),'Expected existing mounted /data; no root filesystem fallback')
    os.chown(ROOT,UID,GID);os.chmod(ROOT,0o700);os.setgroups([]);os.setgid(GID);os.setuid(UID)
    need(os.geteuid()==UID and os.getegid()==GID,'Could not drop privileges')
    need(not any(os.environ.get(k) for k in ('FLY_API_TOKEN','OPENAI_API_KEY','ANTHROPIC_API_KEY','GITHUB_TOKEN','GOOGLE_APPLICATION_CREDENTIALS')),'No service credentials allowed')
    need((ROOT/'runtime/models').is_dir() and (ROOT/'archives').is_dir(),'Existing verified model installation and archives required; no downloads')
    need(count_jobs()==0,'Nonempty staging queue; no test')
    with (ROOT/'install.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        start=time.monotonic()
        subprocess.run([sys.executable,str(APP/'worker.py'),'--data',str(ROOT),'verify-native'],
                       cwd=APP,check=True,timeout=780,pass_fds=(lock.fileno(),))
    need(count_jobs()==0,'Staging queue unexpectedly changed')
    print(f'NATIVE_PROFILE_READY: actual worker, five native speakers and ten sustained notes verified on existing volume; {time.monotonic()-start:.1f}s; no queue rows or API calls',flush=True)

if __name__=='__main__':main()
