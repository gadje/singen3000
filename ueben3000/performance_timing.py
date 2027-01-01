"""Reviewed score-time to performance-time mapping, no note generation.

A timing review is source- and canonical-score bound. It must explicitly give
an exact rational performed time for every written note boundary, bar boundary,
and chosen metronome beat, including ties merged by the canonical parser.
Source-specific swing, ritardando, rubato and fermata choices are never guessed
here. Every voice, bar and metronome shares the same map.
"""
import copy
from fractions import Fraction
import re
from pipeline import digest,require
from job_format import require_native,note_grid

RATIONAL=re.compile(r'(?:0|[1-9][0-9]{0,8})(?:/[1-9][0-9]{0,8})?\Z')

def rational(v):
    require(isinstance(v,str) and RATIONAL.fullmatch(v),'Expected nonnegative exact rational')
    return Fraction(v)

def required_positions(parsed):
    bars={rational(x) for x in parsed['bar_starts_q']}
    points=set(bars)
    for part in parsed['parts']:
        for note in part['notes']:
            onset=rational(note['q_start']);end=onset+rational(note['q_duration'])
            points.update((onset,end))
    return points

def validate_timing(plan,canonical,parsed):
    require(isinstance(plan,dict) and set(plan)=={'format','source_sha','canonical_sha','method','anchors','beat_positions'} and
            plan['format']=='ueben-reviewed-performance-timing-1' and plan['source_sha']==canonical['source_sha'] and
            plan['canonical_sha']==digest(canonical) and plan['method']=='independent-visual-performance-review','Unverified performance timing scope')
    total=rational(parsed['bar_starts_q'][-1]);anchors=plan['anchors']
    require(isinstance(anchors,list) and 2<=len(anchors)<=100000 and all(isinstance(a,list) and len(a)==2 for a in anchors),'Missing explicit performance anchors')
    pairs=[(rational(a),rational(b)) for a,b in anchors]
    require(pairs[0]==(0,0) and pairs[-1][0]==total and 0<pairs[-1][1]<=1200,'Performance extent differs from source')
    require(all(a[0]<b[0] and a[1]<b[1] for a,b in zip(pairs,pairs[1:])),'Nonmonotone performance time')
    timing=dict(pairs)
    beats=plan['beat_positions']
    require(isinstance(beats,list) and 1<=len(beats)<=16000,'Explicit source beat grid required')
    beats=[rational(q) for q in beats]
    require(beats[0]==0 and beats[-1]<total and all(a<b for a,b in zip(beats,beats[1:])),'Invalid exact beat positions')
    bars=set(rational(q) for q in parsed['bar_starts_q'][:-1])
    require(bars<=set(beats),'Metronome must include every written bar start')
    require(required_positions(parsed)|set(beats)<=set(timing),'Missing note, bar or beat timing anchor')
    return timing,beats

def apply_timing(job,meta,canonical,parsed,plan):
    timing,beats=validate_timing(plan,canonical,parsed)
    require_native(job)
    require(job['source_sha256']==meta['sha256']==canonical['source_sha'] and job['musicxml_sha256']==canonical['musicxml_sha'] and
            job['player_metadata_sha256']==digest(meta),'Native base and reviewed canonical identity differ')
    j=copy.deepcopy(job);m=copy.deepcopy(meta);bpm=parsed['bpm'];scale=Fraction(j['sample_rate'],j['hop_size'])
    require(m['bpm']==bpm and m['voices']==[p['label'] for p in parsed['parts']] and
            m['printedBars']==parsed['printed_bars'],'Player source scope differs')
    fixed=lambda q:round(q*60/bpm*scale)
    frame=lambda q:round(timing[q]*scale)
    bars=[rational(x) for x in parsed['bar_starts_q']]
    require(j['bar_frames']==[fixed(q) for q in bars] and m['starts']==[float(q*60/bpm) for q in bars],'Original timing differs from canonical')
    expected=[];music=[]
    require([p['part'] for p in j['parts']]==[p['part'] for p in parsed['parts']],'Native voice order differs')
    for i,(native,part) in enumerate(zip(j['parts'],parsed['parts'])):
        notes=note_grid(native)
        require(len(notes)==len(part['notes']),'Native note count differs')
        for n,original in zip(notes,part['notes']):
            a=rational(original['q_start']);b=a+rational(original['q_duration'])
            require((n['start_frame'],n['end_frame'],n['midi'])==(fixed(a),fixed(b),original['midi']),'Native base note differs from canonical score')
            expected.append((i,fixed(a),fixed(b),n['midi']))
            n['start_frame']=frame(a);n['end_frame']=frame(b)
            music.append([float(timing[a]),float(timing[b]-timing[a]),i,[n['midi']]])
    # Validate exactly the previous player's note grid before changing it.
    current=[(v,round(s*float(scale)),round((s+d)*float(scale)),p[0]) for s,d,v,p in m['music'] if len(p)==1]
    require(len(current)==len(m['music']) and sorted(current)==sorted(expected),'Original player note grid differs')
    m['starts']=[float(timing[q]) for q in bars];m['music']=sorted(music,key=lambda n:(n[0],n[2]))
    m['beatTimes']=[float(timing[q]) for q in beats]
    j['bar_frames']=[frame(q) for q in bars];j['frames_total']=j['bar_frames'][-1]
    # The previously reviewed pronunciation/source receipt and the exact
    # performance plan bind the new job. No profile or voice settings change.
    j['review_sha256']=digest({'original_review_sha':job['review_sha256'],'performance_timing_sha':digest(plan)})
    j['player_metadata_sha256']=digest(m)
    require_native(j)
    require(all(a<b for a,b in zip(m['beatTimes'],m['beatTimes'][1:])),'Collapsed beat timing')
    return j,m
