"""Conservative, local MusicXML parser for reviewed, linear vocal scores."""
from fractions import Fraction as F
from pathlib import Path, PurePosixPath
import hashlib
import re
import xml.etree.ElementTree as ET
import zipfile

MAX_XML = 16 * 1024 * 1024
MIDI_BASE = {'C':0,'D':2,'E':4,'F':5,'G':7,'A':9,'B':11}
BEATS = {'whole':4,'half':2,'quarter':1,'eighth':F(1,2),'16th':F(1,4)}


def need(ok, message):
    if not ok:
        raise ValueError(message)


def digest(path):
    with Path(path).open('rb') as f:
        return hashlib.file_digest(f, 'sha256').hexdigest()


def xml_root(raw):
    need(len(raw) <= MAX_XML, 'XML exceeds size limit')
    # Normal MusicXML external DTD declarations are accepted, but no entities or internal subsets.
    need(b'\x00' not in raw and not re.search(br'<!ENTITY|<!DOCTYPE[^>]*\[', raw, re.I), 'Unsupported XML encoding/entity declaration')
    root = ET.fromstring(raw)
    for node in root.iter():
        if '}' in node.tag:
            node.tag = node.tag.split('}',1)[1]
    return root


def load_xml(path):
    path = Path(path)
    need(path.stat().st_size <= MAX_XML, 'MusicXML input exceeds size limit')
    if path.suffix.lower() == '.mxl' or zipfile.is_zipfile(path):
        with zipfile.ZipFile(path) as z:
            def read(name):
                entries = [x for x in z.infolist() if x.filename == name]
                need(len(entries)==1 and entries[0].file_size <= MAX_XML, 'Missing, duplicate or oversized archive entry')
                return z.read(entries[0])
            c = xml_root(read('META-INF/container.xml'))
            roots = c.findall('.//rootfile')
            need(len(roots)==1, 'Expected exactly one MusicXML rootfile')
            name = roots[0].get('full-path','')
            p = PurePosixPath(name)
            need(name and not p.is_absolute() and '..' not in p.parts and '\\' not in name, 'Unsafe rootfile path')
            root = xml_root(read(name))
    else:
        root = xml_root(path.read_bytes())
    need(root.tag=='score-partwise','Only score-partwise MusicXML is supported')
    return root


def text(el, path, default=''):
    return (el.findtext(path, default) or '').strip()


def fraction(s, message):
    try:
        return F(s)
    except (ValueError, ZeroDivisionError, TypeError):
        raise ValueError(message) from None


def dur(el, div):
    n = fraction(text(el,'duration'), 'Missing or invalid MusicXML duration')
    need(n > 0 and div > 0, 'Nonpositive duration/divisions')
    return n / div


def pitch(note):
    p = note.find('pitch')
    need(p is not None, 'Unpitched notes must be resolved before preparation')
    step = text(p,'step'); alter = fraction(text(p,'alter','0'),'Invalid accidental')
    octave = fraction(text(p,'octave'),'Invalid octave')
    need(step in MIDI_BASE and alter.denominator==octave.denominator==1, 'Microtones or invalid pitch not supported')
    m = int(12*(octave+1)+MIDI_BASE[step]+alter)
    need(21 <= m <=108, 'Pitch outside supported player range')
    return m


def tempos(direction):
    out=[]
    for s in direction.findall('sound'):
        if s.get('tempo') is not None:
            out.append(fraction(s.get('tempo'),'Invalid sound tempo'))
        if any(s.get(k) is not None for k in ('dacapo','dalsegno','tocoda','fine','segno','coda')):
            raise ValueError('Unfold repeat/jump directions before preparation')
    for m in direction.findall('direction-type/metronome'):
        unit = text(m,'beat-unit'); per = text(m,'per-minute')
        need(unit in BEATS and per and len(m.findall('beat-unit'))==1, 'Ambiguous metronome marking; normalise score first')
        dots = len(m.findall('beat-unit-dot'))
        out.append(F(BEATS[unit])*sum((F(1,2**i) for i in range(dots+1)),F(0))*fraction(per,'Invalid metronome rate'))
    return out


def scan(path, *, allow_pickup=False, allow_short_final=False):
    root=load_xml(path)
    tracks={}; reference=None; seen_parts=set(); all_tempos=[]
    for part in root.findall('part'):
        pid=part.get('id'); need(pid and pid not in seen_parts,'Duplicate/missing part ID'); seen_parts.add(pid)
        measures=part.findall('measure'); need(measures,'Part is empty')
        pos=F(0); div=F(0); nominal=None; bars=[]
        for mi,measure in enumerate(measures):
            raw_number=measure.get('number','')
            need(raw_number.isdecimal() and len(raw_number)<=4, 'Normalise nonnumeric printed bar labels before preparation')
            number=int(raw_number); cur=F(0); furthest=F(0); previous=None
            if measure.find('.//repeat') is not None or measure.find('.//ending') is not None or measure.find('.//segno') is not None or measure.find('.//coda') is not None:
                raise ValueError('Unfold repeats, endings and jumps before preparation')
            for e in measure:
                if e.tag=='attributes':
                    if e.find('transpose') is not None:
                        raise ValueError('Export sounding/concert pitch before preparation')
                    if e.find('divisions') is not None:
                        div=fraction(text(e,'divisions'),'Invalid divisions'); need(div>0,'Invalid divisions')
                    ts=e.find('time')
                    if ts is not None:
                        need(cur==0 and len(ts.findall('beats'))==len(ts.findall('beat-type'))==1,'Complex or mid-bar meter must be resolved')
                        beats=fraction(text(ts,'beats'),'Invalid beats'); bt=fraction(text(ts,'beat-type'),'Invalid beat type')
                        need(beats>0 and bt>0,'Invalid meter'); nominal=beats*4/bt
                elif e.tag=='direction':
                    all_tempos.extend(tempos(e))
                    # Textual navigation instructions need a human check; no guessing.
                    for w in e.findall('direction-type/words'):
                        if re.search(r'\b(?:D\.?\s*C\.?|D\.?\s*S\.?|da capo|dal segno|to coda|fine)\b', (w.text or ''), re.I):
                            raise ValueError('Resolve textual navigation before preparation')
                elif e.tag=='sound':
                    if e.get('tempo') is not None: all_tempos.append(fraction(e.get('tempo'),'Invalid tempo'))
                    need(not any(e.get(k) is not None for k in ('dacapo','dalsegno','tocoda','fine','segno','coda')),'Unfold navigation before preparation')
                elif e.tag in ('backup','forward'):
                    d=dur(e,div); cur=cur-d if e.tag=='backup' else cur+d
                    need(cur>=0,'Backup crosses measure start'); furthest=max(furthest,cur); previous=None
                elif e.tag=='note':
                    need(e.find('grace') is None and e.find('cue') is None,'Resolve grace and cue notes in reviewed notation')
                    need(e.find('notations/ornaments') is None and e.find('notations/fermata') is None,'Resolve ornaments and fermatas into explicit timings')
                    d=dur(e,div); staff=text(e,'staff','1'); voice=text(e,'voice','1'); key=(pid,staff,voice)
                    chord=e.find('chord') is not None
                    if chord:
                        need(previous is not None and previous[0]==key,'Chord without matching prior note')
                        start=previous[1]
                    else:
                        start=cur; cur+=d; previous=(key,start)
                    furthest=max(furthest,start+d)
                    rest=e.find('rest') is not None
                    lyrics={}
                    for l in e.findall('lyric'):
                        verse=l.get('number','1'); need(verse not in lyrics,'Duplicate lyric verse')
                        lyric=''.join((v.text or '') for v in l.findall('text')).strip()
                        lyrics[verse]={'text':lyric,'extend':l.find('extend') is not None,'syllabic':text(l,'syllabic')}
                    ties={x.get('type') for x in e.findall('tie')} or {x.get('type') for x in e.findall('notations/tied')}
                    need(ties<= {'start','stop'},'Ambiguous tie notation')
                    tracks.setdefault(key,[]).append({'q_start':pos+start,'q_duration':d,'midi':None if rest else pitch(e),'bar':number,'lyrics':lyrics,'ties':ties})
            need(nominal is not None and furthest>0,'Empty bar or missing time signature')
            short_ok=(mi==0 and (allow_pickup or measure.get('implicit')=='yes')) or (mi==len(measures)-1 and allow_short_final)
            need(furthest==nominal or short_ok and furthest<nominal,f'Bar {number} in part {pid}: duration {furthest} differs from meter {nominal}; correct the transcription or explicitly allow pickup/final bar')
            bars.append((number,pos,furthest)); pos+=furthest
        if reference is None: reference=bars
        else: need(reference==bars,'Parts have different bar boundaries or printed numbers')
    need(reference and tracks,'No score tracks')
    need(len(reference)<=1000,'Too many bars for player')
    return root,tracks,reference,all_tempos


def track_id(key):
    return '/'.join(key)


def merge_ties(events, verse):
    notes=[]; active=None; end=F(0)
    for e in sorted(events,key=lambda e:e['q_start']):
        start=e['q_start']; dur=e['q_duration']
        need(start>=end,'Selected vocal line contains overlapping notes; split divisi explicitly')
        end=start+dur
        if e['midi'] is None:
            need(active is None,'Tie interrupted by a rest'); continue
        lyric=e['lyrics'].get(verse,{'text':'','extend':False,'syllabic':''})
        if e['lyrics'] and verse not in e['lyrics']:
            raise ValueError('Selected verse absent on notated lyric; review verse assignment')
        if 'stop' in e['ties']:
            need(active is not None and active['midi']==e['midi'] and active['start']+active['duration']==start,'Broken tie chain')
            need(not lyric['text'] or lyric['text']==active['lyric']['text'],'Tied continuation has a different lyric; resolve manually')
            active['duration']+=dur
            if 'start' not in e['ties']:
                notes.append(active); active=None
        else:
            need(active is None,'Unclosed tie chain')
            note={'start':start,'duration':dur,'midi':e['midi'],'bar':e['bar'],'lyric':lyric}
            if 'start' in e['ties']: active=note
            else: notes.append(note)
    need(active is None,'Unclosed tie at end of score'); need(notes,'Selected lane has no notes')
    return notes


def score(path, mapping):
    from job_format import PARTS
    need(isinstance(mapping,dict),'Expected mapping object')
    bpm=mapping.get('bpm'); need(type(bpm) is int and 30<=bpm<=200,'Explicit integer quarter-note BPM 30–200 required')
    root,tracks,bars,tempos_found=scan(path,allow_pickup=mapping.get('allow_pickup') is True,allow_short_final=mapping.get('allow_short_final') is True)
    need(all(t==bpm for t in tempos_found),'Score has conflicting or variable tempo; resolve first (v1 player uses fixed BPM)')
    selections=mapping.get('parts'); need(isinstance(selections,list) and 1<=len(selections)<=12,'Explicit part mappings required')
    chosen=set(); codes=set(); labels=set(); result=[]
    for m in selections:
        key=(m['part_id'],str(m.get('staff','1')),str(m.get('voice','1'))); code=m['part']; label=m.get('label',code)
        need(key in tracks and key not in chosen and code in PARTS and code not in codes,'Unknown or duplicate lane/part mapping')
        need(isinstance(label,str) and 0<len(label.strip())<=32 and label not in labels,'Invalid or duplicate label')
        chosen.add(key); codes.add(code); labels.add(label)
        notes=merge_ties(tracks[key],str(m.get('verse','1')))
        result.append({'part':code,'label':label,'lane':track_id(key),'notes':[{'id':f'{code}:{i+1}','q_start':str(n['start']),'q_duration':str(n['duration']),'midi':n['midi'],'bar':n['bar'],'lyric':n['lyric']} for i,n in enumerate(notes)]})
    ignored=mapping.get('ignore_lanes',{}); need(isinstance(ignored,dict) and all(isinstance(v,str) and v.strip() for v in ignored.values()),'Ignored lanes need explicit reasons')
    other={track_id(k) for k,v in tracks.items() if k not in chosen and any(n['midi'] is not None for n in v)}
    need(other==set(ignored),'Every unselected pitched lane must have an explicit ignore reason')
    title=mapping.get('title') or text(root,'work/work-title') or text(root,'movement-title')
    composer=mapping.get('composer') or next(((e.text or '').strip() for e in root.findall('identification/creator') if e.get('type')=='composer'),'')
    for s,limit in ((title,100),(composer,80)):
        need(isinstance(s,str) and 0<len(s.strip())<=limit and not re.search(r'[<>&"\x00-\x1f]',s),'Explicit safe title and composer required for player')
    total=bars[-1][1]+bars[-1][2]
    need(total*60/bpm<=1200,'Piece exceeds player duration limit')
    return {'title':title,'composer':composer,'bpm':bpm,'parts':result,'bar_starts_q':[str(b[1]) for b in bars]+[str(total)],'printed_bars':[b[0] for b in bars]}
