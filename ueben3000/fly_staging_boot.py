"""Fly staging-only volume smoke test. Never render/publish a choir piece."""
import os
from pathlib import Path
import signal
import sqlite3
import stat
import subprocess
import sys

ROOT = Path("/data")
UID = GID = 10001
os.umask(0o077)
signal.alarm(60)
if not os.path.ismount(ROOT) or ROOT.is_symlink() or not ROOT.is_dir():
    raise RuntimeError("Missing real /data volume; refusing root filesystem fallback")
if os.getuid() != 0:
    raise RuntimeError("Expected root solely for initial volume ownership")
# Mount root ownership only, never recursively chown existing data.
os.chown(ROOT, UID, GID)
os.chmod(ROOT, 0o700)
os.setgroups([])
os.setgid(GID)
os.setuid(UID)
assert os.geteuid() == UID and os.getegid() == GID
assert stat.S_IMODE(ROOT.stat().st_mode) == 0o700

probe = ROOT / ".staging-volume-probe"
db = ROOT / "queue.sqlite3"
if probe.exists():
    if probe.is_symlink() or probe.read_text() != "ueben3000-first-boot\n":
        raise RuntimeError("Unexpected existing staging probe")
    if not db.is_file() or db.is_symlink():
        raise RuntimeError("Queue database did not persist across shutdown")
    second = True
else:
    if db.exists():
        raise RuntimeError("Unexpected existing queue; refusing to modify it")
    second = False

result = subprocess.run([sys.executable, "/app/worker.py", "--data", str(ROOT), "list"],
                        check=True, capture_output=True, text=True, timeout=30)
if result.stdout.strip() != "[]":
    raise RuntimeError("Expected an empty staging queue")
with sqlite3.connect(f"file:{db}?mode=ro", uri=True) as conn:
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0] == 0
if not second:
    with probe.open("x") as f:
        f.write("ueben3000-first-boot\n")
        f.flush()
        os.fsync(f.fileno())
    fd = os.open(ROOT, os.O_DIRECTORY)
    try:
        os.fsync(fd)
    finally:
        os.close(fd)
print("Staging persistence verified on second boot" if second else "First staging boot: queue created", flush=True)
