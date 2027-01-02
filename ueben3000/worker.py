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

from job_format import canonical, job_id, require_native, note_grid, PROFILE

ROOT = Path(__file__).resolve().parent
RUNTIME_FILES = ('renderer.py', 'restore.py', 'verify.py', 'preferences.json', 'runtime-manifest.json', 'requirements.txt','d3_native.py','native_variance.py','native_integrity.py','rest_cleanup.py','synthesis-quality.json')
MAX_INPUT_BYTES = 16 * 1024 * 1024


@contextlib.contextmanager
def exclusive(path):
    with os.fdopen(os.open(path,os.O_WRONLY|os.O_CREAT|os.O_APPEND|os.O_NOFOLLOW,0o600),'a') as lock:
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
    if runtime.is_symlink(): raise RuntimeError('Unsafe runtime symlink')
    for name in RUNTIME_FILES:
        dst = runtime / name
        src = ROOT / 'runtime' / name
        if dst.is_symlink(): raise RuntimeError(f'Unsafe runtime file: {name}')
        if dst.exists():
            if not dst.is_file() or dst.read_bytes() != src.read_bytes():
                raise RuntimeError(f'Runtime code mismatch: {name}; use a fresh runtime or explicitly migrate it')
        else:
            shutil.copyfile(src, dst)
    return runtime


def verify_runtime(runtime, owner=None):
    if not (runtime / 'models').is_dir():
        raise RuntimeError('Models missing: initialise with the exact authorised archives first')
    subprocess.run([sys.executable, '-I', str(runtime / 'verify.py')], check=True, timeout=1800, pass_fds=() if owner is None else (owner.fileno(),))


def verify_native_runtime(runtime,owner):
    """Run all five native speaker probes on the installed persistent volume."""
    with tempfile.TemporaryDirectory(prefix='.native-probe-',dir=runtime.parent) as tmp:
        tmp=Path(tmp); payload=tmp/'probe.json';output=tmp/'audio';output.mkdir()
        with payload.open('w') as stream:
            subprocess.run([sys.executable,str(ROOT/'smoke_job.py')],stdout=stream,check=True,timeout=30)
        with exclusive(runtime/'queue.lock') as lock:
            subprocess.run([sys.executable,'-I',str(ROOT/'render_job.py'),str(runtime),str(payload),str(output)],
                           check=True,timeout=1800,pass_fds=(lock.fileno(),owner.fileno()))
        job=json.loads(payload.read_text()); report=check_output(output,job,job_id(job))
        if len(report['parts'])!=5 or sum(p['checked_sustained_runs'] for p in report['parts'])!=10:
            raise RuntimeError('Native five-speaker probe did not verify all ten notes')
        if len({p['sha256'] for p in report['parts']})!=5:raise RuntimeError('Native speaker probe outputs were not distinct')

def enqueue(db, job):
    require_native(job)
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


def check_output(output, job, ident, *, allow_review_flags=False):
    require_native(job)
    report = json.loads((output / 'report.json').read_text())
    if report.get('schema_version')!=2 or report.get('synthesis_profile')!=PROFILE or not report.get('native_model_fingerprints'):
        raise ValueError('Missing approved native render and model fingerprint report')
    profile=json.loads((ROOT/'runtime/synthesis-quality.json').read_text())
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
        notes=note_grid(next(source for source in job['parts'] if source['part']==part))
        durations=[n['end_frame']-n['start_frame'] for n in notes]
        if p.get('checked_sustained_runs')!=sum(n>=24 for n in durations) or p.get('short_runs_requiring_review')!=sum(n<24 for n in durations):
            raise ValueError('Sustained-note QA report incomplete')
        flags=p.get('sustained_flags')
        if not isinstance(flags,list) or any(not isinstance(f,dict) or set(f)!={'note_index','reason'} or type(f['note_index']) is not int or not 0<=f['note_index']<len(durations) or durations[f['note_index']]<24 or f['reason'] not in ('silent','pitch-or-periodicity') for f in flags) or len({f['note_index'] for f in flags})!=len(flags):
            raise ValueError('Invalid sustained-note review report')
        if flags and not allow_review_flags:
            raise ValueError('Unresolved sustained-note review flags; approval and packaging blocked')
        expected=set(profile['variance']['model_parameters'][p['voice']])
        if not p.get('score_aware_rest_cleanup') or not p.get('native') or not p.get('native_duration_model_speaker') or not p.get('native_pitch_model_speaker'):
            raise ValueError('Missing approved native predictor/rest report')
        if bool(p.get('variance_file_sha256')) != bool(expected):raise ValueError('Variance fingerprints missing or unexpected')
        for q in p['native']:
            if q.get('duration_predictor_calls')!=1 or q.get('pitch_predictor_calls')!=1 or q.get('variance_predictor_calls')!=(1 if expected else 0) or set(q.get('variance_parameters',[]))!=expected:
                raise ValueError('Incorrect native prediction report')
        path = output / p['file']
        with path.open('rb') as stream:
            if hashlib.file_digest(stream, 'sha256').hexdigest() != p['sha256']:
                raise ValueError('Output hash mismatch')
        with wave.open(str(path), 'rb') as w:
            if (w.getframerate(), w.getnframes(), w.getnchannels(), w.getsampwidth()) != (job['sample_rate'], samples, 1, 2):
                raise ValueError('Output duration/format mismatch')
    return report


def render(root, runtime, db, row, owner):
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
                subprocess.run([sys.executable, '-I', str(ROOT / 'render_job.py'), str(runtime), str(stage / 'input.json'), str(stage / 'audio')], check=True, timeout=3600, stdout=stream, stderr=subprocess.STDOUT, pass_fds=(lock.fileno(),owner.fileno()))
            check_output(stage / 'audio', json.loads(row['payload']), ident, allow_review_flags=True)
            destination = outputs / attempt
            (stage / 'audio').rename(destination)
        finish(db, ident, 'Needs review', output=str(destination.relative_to(root)), log=str(log.relative_to(root)))
        print(f'{ident}: Needs review', flush=True)
        return True
    except Exception as exc:
        finish(db, ident, 'Failed', log=str(log.relative_to(root)), error=f'{type(exc).__name__}: {str(exc)[:300]}')
        print(f'{ident}: Failed (inspect private log)', flush=True)
        return False


def repair(root,db,ident,*,context_only=False):
    """Repair a retained Needs review candidate, atomically select only improvement."""
    with exclusive(root/'worker.lock') as owner:
        runtime=install_scripts(root)
        row=db.execute("SELECT * FROM jobs WHERE id=? AND state='Needs review'",(ident,)).fetchone()
        if row is None:raise ValueError('Expected retained candidate needing review')
        source=(root/row['output']).resolve(strict=True)
        if not source.is_relative_to(root/'outputs') or not source.is_dir():raise ValueError('Invalid retained output')
        job=require_native(json.loads(row['payload']))
        original=check_output(source,job,ident,allow_review_flags=True)
        initial=sum(len(p['sustained_flags']) for p in original['parts'])
        if not initial:return (0,0)
        logdir=root/'logs';logdir.mkdir(exist_ok=True,mode=0o700)
        attempt=ident+'-repair-'+uuid.uuid4().hex[:8]
        with tempfile.TemporaryDirectory(prefix='.repair-',dir=root/'outputs') as staging:
            stage=Path(staging);payload=stage/'input.json';payload.write_bytes(row['payload']);output=stage/'audio';output.mkdir()
            with exclusive(runtime/'queue.lock') as lock,(logdir/(attempt+'.log')).open('w') as stream:
                subprocess.run([sys.executable,'-I',str(ROOT/'repair_job.py'),str(runtime),str(payload),str(source),str(output),*(['--native-context-only'] if context_only else [])],
                  check=True,timeout=3000,stdout=stream,stderr=subprocess.STDOUT,pass_fds=(lock.fileno(),owner.fileno()))
            candidate=check_output(output,job,ident,allow_review_flags=True)
            after=0
            for old,new in zip(original['parts'],candidate['parts']):
                a={x['note_index'] for x in old['sustained_flags']};b={x['note_index'] for x in new['sustained_flags']}
                if not b<=a:raise ValueError('Repair introduced a new flag')
                after+=len(b)
                if a==b and old['sha256']!=new['sha256']:raise ValueError('Changed stem without reducing flags')
            if after>=initial:return initial,initial
            if context_only:
                # Independently check every category on old and proposed PCM
                # before changing the retained row, not just sustained flags.
                from pipeline_pcm import pcm_check
                previous=pcm_check(source,job,original);proposed=pcm_check(output,job,candidate)
                for old,new in zip(previous,proposed,strict=True):
                    if (not set(new['short_flags'])<=set(old['short_flags']) or not set(new['connection_flags'])<=set(old['connection_flags'])
                        or new['rest_noise_samples']>old['rest_noise_samples'] or new['peak']>.90):
                        return initial,initial
            destination=root/'outputs'/attempt;output.rename(destination)
            # Original remains on volume. Switch only if the exact original
            # row still needs review. Approval/package remains a separate gate.
            with db:
                db.execute('BEGIN IMMEDIATE')
                changed=db.execute("UPDATE jobs SET output=?,log=?,updated=? WHERE id=? AND state='Needs review' AND output=?",
                    (str(destination.relative_to(root)),str((logdir/(attempt+'.log')).relative_to(root)),time.time(),ident,row['output']))
                if changed.rowcount!=1:raise ValueError('Retained review row changed')
        return initial,after


def run(root, db, limit):
    with exclusive(root / 'worker.lock') as owner:
        runtime=root/'runtime'; runtime.mkdir(exist_ok=True,mode=0o700)
        if runtime.is_symlink():raise RuntimeError('Unsafe runtime symlink')
        with exclusive(runtime/'queue.lock'):
            runtime=install_scripts(root)
            with db:
                db.execute("UPDATE jobs SET state='Failed',error='Interrupted render; explicit retry required',updated=? WHERE state='Rendering'", (time.time(),))
        if not db.execute("SELECT id FROM jobs WHERE state='Queued' LIMIT 1").fetchone():
            print('Queue empty')
            return True
        verify_runtime(runtime,owner)
        verify_native_runtime(runtime,owner)
        ok=True
        for _ in range(limit):
            row=claim(db)
            if row is None:break
            if not render(root,runtime,db,row,owner):ok=False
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
    sub.add_parser('verify-native')
    en = sub.add_parser('enqueue')
    en.add_argument('input', type=Path)
    sub.add_parser('list')
    process = sub.add_parser('run')
    process.add_argument('--limit', type=int, default=2, choices=(1, 2))
    for verb in ('retry','approve','repair'):
        p = sub.add_parser(verb)
        p.add_argument('id')
    args = ap.parse_args()
    root = args.data.resolve()
    with contextlib.closing(connect(root)) as db:
        if args.command == 'init':
            with exclusive(root / 'worker.lock') as owner:
                runtime = install_scripts(root)
                subprocess.run([sys.executable, '-I', str(runtime / 'restore.py'), str(args.archives.resolve())], check=True, timeout=3600, pass_fds=(owner.fileno(),))
        elif args.command == 'verify':
            with exclusive(root / 'worker.lock') as owner:
                verify_runtime(install_scripts(root),owner)
        elif args.command == 'verify-native':
            with exclusive(root/'worker.lock') as owner:
                runtime=install_scripts(root);verify_runtime(runtime,owner);verify_native_runtime(runtime,owner)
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
        elif args.command == 'repair':
            before,after=repair(root,db,args.id)
            print(f'Targeted repair: {before} -> {after} flags; Needs review')
        elif args.command == 'approve':
            with exclusive(root/'worker.lock'):
                row = db.execute("SELECT * FROM jobs WHERE id=? AND state='Needs review'", (args.id,)).fetchone()
                if row is None:
                    raise ValueError('Expected job needing review')
                check_output(root / row['output'], json.loads(row['payload']), row['id'])
                change_state(db, args.id, 'Needs review', 'Approved')
        return 0


if __name__ == '__main__':
    sys.exit(main())

