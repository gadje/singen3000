"""Validate explicitly reviewed, model-ready input; never infer missing music."""
import hashlib
import json
import math
import re

MAX_FRAMES = 103360  # about 20 min at 44100/512
MAX_PHRASE = 3000
PARTS = frozenset('S S1 S2 A A1 A2 T T1 T2 B B1 B2'.split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def number(value, low, high):
    return type(value) in (float, int) and low <= value <= high and math.isfinite(value)


def validate(job):
    require(isinstance(job, dict) and job.get('schema_version') == 1, 'Expected schema_version 1')
    require(isinstance(job.get('source_sha256'), str) and re.fullmatch('[a-f0-9]{64}', job['source_sha256']), 'Source SHA-256 required')
    require(isinstance(job.get('title'), str) and 0 < len(job['title'].strip()) <= 200, 'Title required')
    require(job.get('score_verified') is True and job.get('render_permission_confirmed') is True, 'Score and private rendering permission must be confirmed by reviewer')
    require(isinstance(job.get('reviewed_by'), str) and 0 < len(job['reviewed_by'].strip()) <= 200, 'Reviewer required')
    require(job.get('sample_rate') == 44100 and job.get('hop_size') == 512, 'Expected 44100 Hz and hop size 512')
    require(integer(job.get('context_padding_frames',0),0,64), 'Invalid phrase context padding')
    total = job.get('frames_total')
    require(integer(total, 1, MAX_FRAMES), 'Invalid timeline length')
    parts = job.get('parts')
    require(isinstance(parts, list) and 1 <= len(parts) <= 12, 'Expected 1–12 vocal parts')
    seen = set()
    for part in parts:
        require(isinstance(part, dict), 'Invalid part')
        name = part.get('part')
        require(isinstance(name, str) and name in PARTS and name not in seen, 'Unknown or duplicate part')
        seen.add(name)
        phrases = part.get('phrases')
        require(isinstance(phrases, list) and 1 <= len(phrases) <= MAX_FRAMES, 'Missing phrases')
        end = 0
        for phrase in phrases:
            require(isinstance(phrase, dict), 'Invalid phrase')
            phones, durations = phrase.get('phonemes'), phrase.get('durations')
            require(isinstance(phones, list) and 1 <= len(phones) <= MAX_PHRASE and all(isinstance(p, str) and 0 < len(p) <= 50 for p in phones), 'Invalid phonemes')
            require(isinstance(durations, list) and len(durations) == len(phones) and all(integer(d, 1, MAX_PHRASE) for d in durations), 'Invalid phoneme durations')
            length = sum(durations)
            start = phrase.get('start_frame')
            require(length <= MAX_PHRASE and integer(start, end, total-length), 'Phrase exceeds timeline or overlaps previous phrase')
            end = start + length
            runs = phrase.get('f0_runs')
            require(isinstance(runs, list) and 1 <= len(runs) <= length, 'Missing f0 runs')
            require(all(isinstance(r, list) and len(r) == 2 and integer(r[0], 1, length) and number(r[1], 0, 2000) for r in runs), 'Invalid f0 run')
            require(sum(r[0] for r in runs) == length and any(r[1] > 0 for r in runs), 'f0 length mismatch or silent phrase')
            langs = phrase.get('language_ids')
            require(langs is None or (isinstance(langs, list) and len(langs) == len(phones) and all(integer(v, 0, 1000) for v in langs)), 'Invalid language IDs')
    return job


def canonical(job):
    validate(job)
    return json.dumps(job, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def job_id(job):
    return hashlib.sha256(canonical(job)).hexdigest()
