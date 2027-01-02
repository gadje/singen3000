"""Validate explicitly reviewed, model-ready input; never infer missing music."""
import hashlib
import json
import math
import re

MAX_FRAMES = 103360  # about 20 min at 44100/512
MAX_PHRASE = 3000
PROFILE = 'choir-d3-native-variance-2026-12-27'
VOWELS = frozenset('aa ae ah ao aw ax ay eh er ey ih iy ow oy uh uw oh'.split())
PARTS = frozenset('S S1 S2 A A1 A2 T T1 T2 B B1 B2'.split())


def require(condition, message):
    if not condition:
        raise ValueError(message)


def integer(value, low, high):
    return type(value) is int and low <= value <= high


def number(value, low, high):
    return type(value) in (float, int) and low <= value <= high and math.isfinite(value)


def validate(job):
    require(isinstance(job, dict) and type(job.get('schema_version')) is int and job['schema_version'] in (1, 2), 'Expected schema_version 1 or 2')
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
    if job['schema_version'] == 2:
        return validate_native(job)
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



def validate_native(job):
    require(job.get('synthesis_profile') == PROFILE, 'Exact approved native synthesis profile required')
    require('context_padding_frames' not in job, 'Legacy fixed padding is not native input')
    total = job['frames_total']
    bars = job.get('bar_frames')
    require(isinstance(bars,list) and len(bars)>=2 and bars[0]==0 and bars[-1]==total
            and all(integer(x,0,total) for x in bars)
            and all(a<b for a,b in zip(bars,bars[1:])), 'Reviewed bar boundaries required')
    seen=set()
    for part in job['parts']:
        require(isinstance(part,dict) and set(part)=={'part','syllables'}, 'Native part must contain only part and syllables')
        name=part['part']
        require(isinstance(name,str) and name in PARTS and name not in seen,'Unknown or duplicate part')
        seen.add(name)
        syllables=part['syllables']
        require(isinstance(syllables,list) and 1<=len(syllables)<=MAX_FRAMES,'Reviewed syllables required')
        prior_end=0
        for syl in syllables:
            require(isinstance(syl,dict) and set(syl)=={'phonemes','nucleus','language','notes'},'Native syllable requires reviewed phones, nucleus, language and note grid')
            # The approved native predictors were verified for English. Refuse rather than substitute.
            require(syl['language']=='en','Only reviewed English-model phonemes are supported by this native profile')
            phones=syl['phonemes']
            require(isinstance(phones,list) and 1<=len(phones)<=50
                    and all(isinstance(p,str) and re.fullmatch('[a-z][a-z0-9_]{0,30}',p) and p not in ('sp','ap') for p in phones), 'Invalid canonical native phonemes')
            nucleus=syl['nucleus']; vowels=[i for i,p in enumerate(phones) if p in VOWELS]
            require(integer(nucleus,0,len(phones)-1) and (bool(vowels) and nucleus==vowels[0] or phones==['m'] and nucleus==0), 'Explicit reviewed vowel nucleus required')
            notes=syl['notes']
            require(isinstance(notes,list) and 1<=len(notes)<=MAX_FRAMES, 'Missing reviewed note grid')
            first=notes[0].get('start_frame') if isinstance(notes[0],dict) else None
            require(integer(first,prior_end,total-1),'Overlapping or invalid syllable')
            cursor=first
            for note in notes:
                require(isinstance(note,dict) and set(note)<= {'start_frame','end_frame','midi','gain'} and {'start_frame','end_frame','midi'}<=set(note), 'Invalid native note')
                require(type(note['start_frame']) is int and note['start_frame']==cursor and integer(note['end_frame'],cursor+1,total),'Noncontiguous syllable notes')
                require(integer(note['midi'],0,127) and number(note.get('gain',1),.05,1.3),'Invalid pitch or written gain')
                cursor=note['end_frame']
            require(cursor-first<=MAX_PHRASE and cursor-first>=len(phones)-nucleus,'Syllable duration unsupported or too short')
            prior_end=cursor
    return job

def require_native(job):
    validate(job)
    require(job['schema_version']==2,'Legacy fixed-pitch/duration input cannot enter the native render worker; rebuild from reviewed score and phoneme data')
    return job

def note_grid(part):
    return [note for syl in part['syllables'] for note in syl['notes']]


def canonical(job):
    validate(job)
    return json.dumps(job, ensure_ascii=False, sort_keys=True, separators=(',', ':'), allow_nan=False).encode('utf-8')


def job_id(job):
    return hashlib.sha256(canonical(job)).hexdigest()
