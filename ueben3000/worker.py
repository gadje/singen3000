"""Private persistent SQLite render queue. No upload/publish code."""
import argparse
import contextlib
import fcntl
import json
import os
from pathlib import Path
import shutil
import sqlite3
import subprocess
import sys
import tempfile
import time
import uuid
import wave
import hashlib

from job_format import canonical, job_id

ROOT = Path(__file__).resolve().parent
RUNTIME_FILES = ('renderer.py', 'restore.py', 'verify.py', 'preferences.json', 'runtime-manifest.json', 'requirements.txt')
MAX_INPUT_BYTES = 16 * 1024 * 1024


@contextlib.contextmanager
def exclusive(path):
    with path.open('a') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield lock


def connect(root):
    root.mkdir(parents=True, exist_ok=True, mode=0o700)
    db = sqlite3.connect(root / 'queue.sqlite3', timeout=10)
    db.row_factory = sqlite3.Row
    db.execute('PRAGMA journal_mode=WAL')
    db.execute('PRAGMA synchronous=FULL')
    db.execute('''CREATE TABLE IF NOT EXISTS jobs (
      id TEXT PRIMARY KEY, source_sha TEXT NOT NULL, title TEXT NOT NULL,
      payload BLOB NOT NULL, state TEXT NOT NULL CHECK(state IN ('Queued','Rendering','Needs review','Approved','Failed')),
      created REAL NOT NULL, updated REAL NOT NULL, attempt INTEGER NOT NULL DEFAULT 0,
      output TEXT, log TEXT, error TEXT
    )''')
    return db


def install_scripts(root):
    runtime = root / 'runtime'
    runtime.mkdir(exist_ok=True, mode=0o700)
    for name in RUNTIME_FILES:
        dst = runtime / name
        src = ROOT / 'runtime' / name
        if dst.exists():
            if not dst.is_file() or dst.read_bytes() != src.read_bytes():
                raise RuntimeError(f'Runtime code mismatch: {name}; use a fresh runtime or explicitly migrate it')
        else:
            shutil.copyfile(src, dst)
    return runtime


def verify_runtime(runtime):
    if not (runtime / 'models').is_dir():
        raise RuntimeError('Models missing: initialise with the exact authorised archives first')
    subprocess.run([sys.executable, '-I', str(runtime / 'verify.py')], check=True, timeout=1800)


def enqueue(db, job):
    payload = canonical(job)
    ident = job_id(job)
    now = time.time()
    with db:
        db.execute('BEGIN IMMEDIATE')
        if db.execute('SELECT id FROM jobs WHERE id=?', (ident,)).fetchone():
            return ident, False
        if db.execute("SELECT id FROM jobs WHERE source_sha=? AND state IN ('Queued','Rendering','Needs review')", (job['source_sha256'],)).fetchone():
            raise ValueError('Another active job exists for this score; review that job first')
        db.execute('INSERT INTO jobs(id,source_sha,title,payload,state,created,updated) VALUES(?,?,?,?,?,?,?)', (ident, job['source_sha256'], job['title'], payload, 'Queued', now, now))
    return ident, True


def claim(db):
    with db:
        db.execute('BEGIN IMMEDIATE')
        job = db.execute("SELECT * FROM jobs WHERE state='Queued' ORDER BY created,id LIMIT 1").fetchone()
        if job is not None:
            db.execute("UPDATE jobs SET state='Rendering',attempt=attempt+1,updated=?,error=NULL WHERE id=?", (time.time(), job['id']))
        return job


def finish(db, ident, state, *, output=None, log=None, error=None):
    with db:
        changed = db.execute("UPDATE jobs SET state=?,updated=?,output=?,log=?,error=? WHERE id=? AND state='Rendering'", (state, time.time(), output, log, error, ident))
        if changed.rowcount != 1:
            raise RuntimeError('Job state changed unexpectedly')


def change_state(db, ident, old, new):
    with db:
        db.execute('BEGIN IMMEDIATE')
        if new == 'Queued':
            row = db.execute('SELECT source_sha FROM jobs WHERE id=? AND state=?', (ident, old)).fetchone()
            if row and db.execute("SELECT id FROM jobs WHERE source_sha=? AND id!=? AND state IN ('Queued','Rendering','Needs review')", (row['source_sha'], ident)).fetchone():
                raise ValueError('Another active job exists for this score')
        changed = db.execute('UPDATE jobs SET state=?,updated=? WHERE id=? AND state=?', (new, time.time(), ident, old))
        if changed.rowcount != 1:
            raise ValueError(f'Expected an existing job in state {old}')


def check_output(output, job, ident):
    report = json.loads((output / 'report.json').read_text())
    samples = job['frames_total'] * job['hop_size']
    expected = [p['part'] for p in job['parts']]
    manifest = json.loads((ROOT / 'runtime' / 'runtime-manifest.json').read_text())
    assignments = manifest['assignments']
    versions = {v['voice']: v['version'] for v in manifest['voices']}
    if report['job_id'] != ident or report['sample_rate'] != job['sample_rate'] or report['samples_per_part'] != samples or [p['part'] for p in report['parts']] != expected:
        raise ValueError('Output report does not match job')
    for p in report['parts']:
        part = p['part']
        if p['file'] != f'{part}.wav' or p['voice'] != assignments[part] or p.get('version') != versions[assignments[part]] or p['samples'] != samples:
            raise ValueError('Wrong voice or output filename')
        if job.get('review_sha256'):
            runs = [r for source in job['parts'] if source['part'] == part for phrase in source['phrases'] for r in phrase['f0_runs'] if r[1] > 0]
            if p.get('checked_sustained_runs') != sum(r[0] >= 24 for r in runs) or p.get('short_runs_requiring_review') != sum(r[0] < 24 for r in runs):
                raise ValueError('Sustained-note QA report incomplete')
        path = output / p['file']
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != p['sha256']:
                raise ValueError('Output hash mismatch')
        with wave.open(str(path), 'rb') as w:
            if (w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()) != (job['sample_rate'], samples, 1, 2):
                raise ValueError('Output duration/format mismatch')
    return report


def render(root, runtime, db, row):
    ident = row['id']
    attempt = f"{ident}-{row['attempt']+1}-{uuid.uuid4().hex[:8]}"
    outputs = root / 'outputs'
    logs = root / 'logs'
    outputs.mkdir(exist_ok=True, mode=0o700)
    logs.mkdir(exist_ok=True, mode=0o700)
    log = logs / (attempt + '.log')
    try:
        with tempfile.TemporaryDirectory(prefix='.stage-', dir=outputs) as staging:
            stage = Path(staging)
            # Keep review payload out of output directory; it may contain private lyrics/notation.
            (stage / 'input.json').write_bytes(row['payload'])
            (stage / 'audio').mkdir()
            with exclusive(runtime / 'queue.lock') as lock, log.open('w') as stream:
                subprocess.run([sys.executable, '-I', str(ROOT / 'render_job.py'), str(runtime), str(stage / 'input.json'), str(stage / 'audio')], check=True, timeout=3600, stdout=stream, stderr=subprocess.STDOUT, pass_fds=(lock.fileno(),))
            check_output(stage / 'audio', json.loads(row['payload']), ident)
            destination = outputs / attempt
            (stage / 'audio').rename(destination)
        finish(db, ident, 'Needs review', output=str(destination.relative_to(root)), log=str(log.relative_to(root)))
        print(f'{ident}: Needs review', flush=True)
        return True
    except Exception as exc:
        finish(db, ident, 'Failed', log=str(log.relative_to(root)), error=f'{type(exc).__name__}: {str(exc)[:300]}')
        print(f'{ident}: Failed (inspect private log)', flush=True)
        return False


def run(root, db, limit):
    with exclusive(root / 'worker.lock'):
        # Only the single lock holder can reconcile previous interrupted runs.
        with db:
            db.execute("UPDATE jobs SET state='Failed',error='Interrupted render; explicit retry required',updated=? WHERE state='Rendering'", (time.time(),))
        if not db.execute("SELECT id FROM jobs WHERE state='Queued' LIMIT 1").fetchone():
            print('Queue empty')
            return True
        runtime = install_scripts(root)
        verify_runtime(runtime)  # fresh five-voice probes, prior to claiming any job
        ok = True
        for _ in range(limit):
            row = claim(db)
            if row is None:
                break
            if not render(root, runtime, db, row):
                ok = False
        return ok


def main():
    os.umask(0o077)
    if not __debug__:
        raise RuntimeError('Run without optimisation')
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--data', type=Path, default=Path(os.environ.get('UEBEN_DATA', './private-data')))
    sub = ap.add_subparsers(dest='command', required=True)
    init = sub.add_parser('init')
    init.add_argument('--archives', type=Path, required=True)
    sub.add_parser('verify')
    en = sub.add_parser('enqueue')
    en.add_argument('input', type=Path)
    sub.add_parser('list')
    process = sub.add_parser('run')
    process.add_argument('--limit', type=int, default=2, choices=(1, 2))
    for verb in ('retry','approve'):
        p = sub.add_parser(verb)
        p.add_argument('id')
    args = ap.parse_args()
    root = args.data.resolve()
    with contextlib.closing(connect(root)) as db:
        if args.command == 'init':
            with exclusive(root / 'worker.lock'):
                runtime = install_scripts(root)
                subprocess.run([sys.executable, '-I', str(runtime / 'restore.py'), str(args.archives.resolve())], check=True, timeout=3600)
        elif args.command == 'verify':
            with exclusive(root / 'worker.lock'):
                verify_runtime(install_scripts(root))
        elif args.command == 'enqueue':
            if args.input.stat().st_size > MAX_INPUT_BYTES:
                raise ValueError('Input exceeds 16 MiB')
            ident, added = enqueue(db, json.loads(args.input.read_text()))
            print(json.dumps({'id': ident, 'added': added}))
        elif args.command == 'list':
            print(json.dumps([dict(r) for r in db.execute('SELECT id,title,state,created,updated,attempt,output,log,error FROM jobs ORDER BY created,id')], indent=2))
        elif args.command == 'run':
            return 0 if run(root, db, args.limit) else 1
        elif args.command == 'retry':
            change_state(db, args.id, 'Failed', 'Queued')
        elif args.command == 'approve':
            row = db.execute("SELECT * FROM jobs WHERE id=? AND state='Needs review'", (args.id,)).fetchone()
            if row is None:
                raise ValueError('Expected job needing review')
            check_output(root / row['output'], json.loads(row['payload']), row['id'])
            change_state(db, args.id, 'Needs review', 'Approved')
        return 0


if __name__ == '__main__':
    sys.exit(main())
