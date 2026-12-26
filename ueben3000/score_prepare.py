"""Prepare private render inputs from a reviewed MusicXML transcription."""
import argparse
import hashlib
import json
import math
import os
from fractions import Fraction as F
from pathlib import Path
import yaml

import job_format
from score_xml import digest, need, scan, score, track_id

ROOT=Path(__file__).resolve().parent
MANIFEST=json.loads((ROOT/'runtime/runtime-manifest.json').read_text())
LOCK=dict(MANIFEST['configuration_sha256'])
for v in MANIFEST['voices']: LOCK.update(v['sha256'])
VOWELS=set('aa ae ah ao aw ax ay eh er ey ih iy ow oy uh uw oh'.split())
RATE=44100; HOP=512


def canonical(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode('utf-8')


def data_sha(value):
    return hashlib.sha256(canonical(value)).hexdigest()


def read_json(path):
    need(path.stat().st_size<=32*1024*1024,'JSON too large')
    return json.loads(path.read_text(encoding='utf-8'))


def write_new(path,value):
    with path.open('x',encoding='utf-8') as f: json.dump(value,f,ensure_ascii=False,indent=2,allow_nan=False); f.write('\n')


def bases(models):
    return {'Shisakune Symphonic':models/'Shisakune-Demo_CN&EN&JP_v4.5.1',
            'Shisakune Smooth':models/'Shisakune-Demo_CN&EN&JP_v4.5.1',
            'Kiiro Soft':models/'kiiro/低音キイロDIFFSINGER Ver. 1.31/Configs',
            'Alex Floarea Awaken':models/'Alex_Floarea_DS','TIGER Disco':models/'tiger'}


def read_locked(models,path):
    path=path.resolve(); models=models.resolve()
    need(path.is_relative_to(models),'Model configuration escapes verified model root')
    key=next((k for k in LOCK if (models.parent/k).resolve()==path),None)
    need(key and path.is_file() and digest(path)==LOCK[key],f'Unverified model configuration: {path.name}')
    return path.read_text(encoding='utf-8-sig')


def inventory(models,name):
    base=bases(models)[name]
    if name=='TIGER Disco':
        config=yaml.safe_load(read_locked(models,base/'dsacoustic/dsconfig.yaml'))
        phones=set(read_locked(models,base/'dsacoustic/phonemes.txt').splitlines()); langs={}
    else:
        config=yaml.safe_load(read_locked(models,base/'dsconfig.yaml'))
        raw=read_locked(models,base/config['phonemes'])
        phones=set(json.loads(raw)) if config['phonemes'].endswith('.json') else set(raw.splitlines())
        langs=json.loads(read_locked(models,base/config['languages'])) if config.get('use_lang_id') else {}
    need(config['sample_rate']==RATE and config['hop_size']==HOP,'Unexpected sample rate or hop')
    return phones,langs


def dictionaries(models,names):
    """Private bank dictionaries are suggestions only, never committed or accepted automatically."""
    loaded={}; result={}
    for name in set(names)|{'Shisakune Symphonic'}:
        path=bases(models)[name]/'dsdur/dsdict-en.yaml'
        if path not in loaded:
            if not path.is_file(): loaded[path]={}
            else:
                need(path.stat().st_size<=32*1024*1024,'Dictionary too large')
                d=yaml.load(path.read_text(encoding='utf-8-sig'),Loader=getattr(yaml,'CSafeLoader',yaml.SafeLoader)) or {}
                entries={}
                for e in d.get('entries',[]):
                    spelling=e.get('grapheme'); p=e.get('phonemes')
                    if isinstance(spelling,str) and isinstance(p,list) and all(isinstance(x,str) for x in p): entries.setdefault(spelling.casefold(),p)
                loaded[path]=entries
        result[name]=loaded[path]
    return result


def suggestion(note, name, phones, langs, dictionaries):
    lyric=note['lyric']['text'].strip().casefold()
    if not lyric or note['lyric']['syllabic'] in ('begin','middle','end'):
        return {'confirmed':False,'phonemes':None,'nucleus':None,'language':'en','reason':'Resolve syllable or melisma manually'}
    # Exact dictionary lookup only; no guessing out-of-vocabulary words.
    raw=dictionaries[name].get(lyric) or dictionaries['Shisakune Symphonic'].get(lyric)
    if raw:
        mapped=[]
        for p in raw:
            short=p.removeprefix('en/')
            chosen=next((x for x in (p,'en/'+short,short) if x in phones),None)
            if chosen is None: break
            mapped.append(chosen)
        vowel=[i for i,p in enumerate(mapped) if p.removeprefix('en/') in VOWELS]
        if len(mapped)==len(raw) and len(vowel)==1 and (not langs or 'en' in langs):
            return {'confirmed':False,'phonemes':mapped,'nucleus':vowel[0],'language':'en','reason':'Dictionary suggestion: manually verify pronunciation and timing'}
    return {'confirmed':False,'phonemes':None,'nucleus':None,'language':'en','reason':'No unambiguous single-syllable dictionary suggestion; supply exact model tokens'}


def draft(source,musicxml,mapping,models):
    parsed=score(musicxml,mapping)
    names=[MANIFEST['assignments'][p['part']] for p in parsed['parts']]
    inv={n:inventory(models,n) for n in set(names)}; dic=dictionaries(models,names)
    pronunciation={}
    for part,name in zip(parsed['parts'],names):
        for note in part['notes']:
            pronunciation[note['id']]=suggestion(note,name,*inv[name],dic)
    return {'format':'ueben-reviewed-score-1','source_sha256':digest(source),'musicxml_sha256':digest(musicxml),'mapping':mapping,'score':parsed,
            'score_verified':False,'render_permission_confirmed':False,'reviewed_by':'','pronunciations':pronunciation}


def frame(q,bpm): return round(F(q)*60*RATE/(bpm*HOP))


def seconds(q,bpm): return float(F(q)*60/bpm)


def allocate(frames,pron):
    phones=pron['phonemes']; n=len(phones); nucleus=pron['nucleus']
    need(type(nucleus) is int and 0<=nucleus<n and frames>=n,'Nucleus or note too short for phonemes')
    explicit=pron.get('durations_frames')
    if explicit is not None:
        need(isinstance(explicit,list) and len(explicit)==n and all(type(x) is int and x>0 for x in explicit) and sum(explicit)==frames,'Explicit phoneme durations must fill note')
        return explicit
    # Initial deterministic suggestion: ~81 ms onset/coda per phone capped by note length.
    result=[1]*n; extra=frames-n
    for i in [*range(nucleus),*range(nucleus+1,n)]:
        allot=min(6,extra//max(1,n-1)); result[i]+=allot; extra-=allot
    result[nucleus]+=extra
    return result


def compile_review(source,musicxml,review,models):
    need(review.get('format')=='ueben-reviewed-score-1','Wrong reviewed score format')
    need(review.get('source_sha256')==digest(source) and review.get('musicxml_sha256')==digest(musicxml),'Source or transcription changed since draft')
    need(review.get('score_verified') is True and review.get('render_permission_confirmed') is True and isinstance(review.get('reviewed_by'),str) and review['reviewed_by'].strip(),'Explicit score and permission review required')
    mapping=review['mapping']; parsed=score(musicxml,mapping)
    need(parsed==review['score'],'Reviewed timing/pitches differ from MusicXML; correct notation and regenerate draft')
    bpm=parsed['bpm']; starts=[seconds(q,bpm) for q in parsed['bar_starts_q']]; total=frame(parsed['bar_starts_q'][-1],bpm)
    marks=mapping.get('marks')
    need(isinstance(marks,list) and len(marks)>=2 and all(isinstance(x,list) and len(x)==2 and type(x[0]) is int and type(x[1]) in (int,float) and .05<=x[1]<=1.3 for x in marks),'Explicit reviewed dynamics marks required')
    need(marks[0][0]==1 and marks[-1][0]==len(starts) and all(a[0]<b[0] for a,b in zip(marks,marks[1:])),'Dynamics must be in order from bar 1 through final boundary')
    pronunciations=review.get('pronunciations'); ids={n['id'] for p in parsed['parts'] for n in p['notes']}
    need(isinstance(pronunciations,dict) and set(pronunciations)==ids,'Every note must have exactly one reviewed pronunciation')
    parts=[]; music=[]; inv={}
    for vi,p in enumerate(parsed['parts']):
        voice=MANIFEST['assignments'][p['part']]
        if voice not in inv: inv[voice]=inventory(models,voice)
        available,langs=inv[voice]; phrases=[]; current=None; end=None
        for n in p['notes']:
            q=F(n['q_start']); duration=F(n['q_duration']); st=frame(q,bpm); en=frame(q+duration,bpm); nf=en-st
            need(1<=nf<=job_format.MAX_PHRASE,'Note duration outside model phrase limit; resolve in notation')
            pron=pronunciations[n['id']]; phones=pron.get('phonemes')
            need(pron.get('confirmed') is True and isinstance(phones,list) and phones and all(isinstance(x,str) and x in available and x not in ('SP','AP','sp','ap') for x in phones),f'{n["id"]}: missing confirmed model pronunciation')
            # Per-token overrides allow mixed-language phrases; otherwise use an explicit language.
            if langs:
                language=pron.get('language'); token_languages=pron.get('token_languages')
                if token_languages is None: token_languages=[language]*len(phones)
                need(isinstance(token_languages,list) and len(token_languages)==len(phones) and all(isinstance(l,str) and l in langs for l in token_languages),f'{n["id"]}: explicit model language mapping required')
                language_ids=[langs[l] for l in token_languages]
            else: language_ids=None
            durations=allocate(nf,pron)
            if current is None or st!=end or sum(current['durations'])+nf>job_format.MAX_PHRASE:
                current={'start_frame':st,'phonemes':[],'durations':[],'f0_runs':[],'language_ids':[] if langs else None}; phrases.append(current)
            hz=440*2**((n['midi']-69)/12)
            current['phonemes'].extend(phones); current['durations'].extend(durations); current['f0_runs'].append([nf,hz])
            if langs: current['language_ids'].extend(language_ids)
            end=en
            music.append([seconds(q,bpm),seconds(duration,bpm),vi,[n['midi']]])
        parts.append({'part':p['part'],'phrases':phrases})
    metadata={'format':'Singen3000-1','sha256':review['source_sha256'],'title':parsed['title'],'composer':parsed['composer'],'bpm':bpm,'voices':[p['label'] for p in parsed['parts']],
              'starts':starts,'printedBars':parsed['printed_bars'],'music':sorted(music,key=lambda n:(n[0],n[2])),'marks':marks}
    job={'schema_version':1,'title':parsed['title'],'source_sha256':review['source_sha256'],'musicxml_sha256':review['musicxml_sha256'],'review_sha256':data_sha(review),'player_metadata_sha256':data_sha(metadata),
         'score_verified':True,'render_permission_confirmed':True,'reviewed_by':review['reviewed_by'],'sample_rate':RATE,'hop_size':HOP,'frames_total':total,'context_padding_frames':18,'parts':parts}
    job_format.validate(job)
    return job,metadata


def main():
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__); sub=parser.add_subparsers(dest='command',required=True)
    p=sub.add_parser('inspect'); p.add_argument('musicxml',type=Path); p.add_argument('--allow-pickup',action='store_true'); p.add_argument('--allow-short-final',action='store_true')
    for cmd in ('draft','build'):
        p=sub.add_parser(cmd); p.add_argument('--source',required=True,type=Path); p.add_argument('--musicxml',required=True,type=Path); p.add_argument('--models',required=True,type=Path)
        if cmd=='draft': p.add_argument('--mapping',required=True,type=Path); p.add_argument('--out',required=True,type=Path)
        else: p.add_argument('--review',required=True,type=Path); p.add_argument('--job-out',required=True,type=Path); p.add_argument('--metadata-out',required=True,type=Path)
    args=parser.parse_args()
    if args.command=='inspect':
        _,tracks,bars,tempos=scan(args.musicxml,allow_pickup=args.allow_pickup,allow_short_final=args.allow_short_final)
        print(json.dumps({'lanes':[{'lane':track_id(k),'pitched_notes':sum(n['midi'] is not None for n in v)} for k,v in tracks.items()],'bars':len(bars),'tempos':[str(t) for t in sorted(set(tempos))]},indent=2))
    elif args.command=='draft': write_new(args.out,draft(args.source,args.musicxml,read_json(args.mapping),args.models))
    else:
        need(not args.job_out.exists() and not args.metadata_out.exists() and args.job_out.resolve()!=args.metadata_out.resolve(),'Use fresh distinct output paths')
        job,meta=compile_review(args.source,args.musicxml,read_json(args.review),args.models)
        write_new(args.job_out,job); write_new(args.metadata_out,meta)
        print(json.dumps({'job_id':job_format.job_id(job),'parts':len(job['parts']),'frames':job['frames_total']}))

if __name__=='__main__': main()
