"""Experimental typed MusicXML parser for verified unpitched technique sidecar.
Original synthetic fixtures only. No actual score, deployed parser, rendering,
publication or network operations. Source bytes and review receipts are bound
by external expected locks. Unknown notation produces a precise hold.
"""
from dataclasses import dataclass
from pathlib import Path
from fractions import Fraction
import hashlib,json,re,xml.etree.ElementTree as ET

MAX_XML=2_000_000
SHA=re.compile(r'^[a-f0-9]{64}$'); ID=re.compile(r'^[A-Za-z0-9_.:-]{1,120}$')
TECH={'whisper':'speech_whisper','shout':'speech_shout'}
PARTS=frozenset('S S1 S2 A A1 A2 T T1 T2 B B1 B2'.split())

def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def bytes_sha(b):return hashlib.sha256(b).hexdigest()
def fragment(node):return ET.tostring(node,encoding='unicode',short_empty_elements=True)
def fragment_sha(node):return bytes_sha(fragment(node).encode())
def qpair(x):return [x.numerator,x.denominator]
def goodsha(x):return isinstance(x,str) and bool(SHA.fullmatch(x))
def valid_id(x):return isinstance(x,str) and bool(ID.fullmatch(x))
def shape(d,fields):return type(d) is dict and set(d)==set(fields.split())

class Hold(ValueError):
    def __init__(self,code,detail,*,node=None,scope=None):
        super().__init__(detail)
        self.issue={'code':code,'detail':detail,'source_scope':scope,'fragment':fragment(node) if node is not None else None,'fragment_sha':fragment_sha(node) if node is not None else None}

def require(ok,code,detail,**kwargs):
    if not ok:raise Hold(code,detail,**kwargs)

@dataclass(frozen=True)
class AdapterLocks:
    source_sha:str; review_shas:tuple; expected_canonical_sha:str
    def __post_init__(self):
        require(goodsha(self.source_sha) and goodsha(self.expected_canonical_sha) and isinstance(self.review_shas,tuple) and len(self.review_shas)==2 and len(set(self.review_shas))==2 and all(goodsha(x) for x in self.review_shas),'lock','Missing separately persisted source/review/canonical locks')

def root_xml(raw):
    require(type(raw) is bytes and 0<len(raw)<=MAX_XML and b'\x00' not in raw and not re.search(br'<!DOCTYPE|<!ENTITY',raw,re.I),'unsafe_xml','DTD/entities, invalid size or encoding held')
    try:root=ET.fromstring(raw)
    except ET.ParseError as ex:raise Hold('malformed_xml',str(ex)) from None
    require(root.tag=='score-partwise','unsupported_xml','Only plain score-partwise MusicXML is supported',node=root)
    return root

def allowed_attrs(node,names,scope):
    require(set(node.attrib)<=set(names),'unsupported_attribute','Unsupported MusicXML attribute; hold for source-specific review',node=node,scope=scope)

def allowed_children(node,names,scope):
    for child in node:
        require(child.tag in names,'unsupported_markup',f'Unsupported <{child.tag}> under <{node.tag}>; retain source and review separately',node=child,scope=scope)

def exact_one(node,tag,scope,optional=False):
    found=node.findall(tag)
    require(len(found)==1 or optional and len(found)==0,'ambiguous_markup',f'Expected {"at most" if optional else "exactly"} one <{tag}>',node=node,scope=scope)
    return found[0] if found else None

def plain(node,scope):
    require(len(node)==0 and (node.text or '').strip()!='','ambiguous_markup','Empty or nested text held',node=node,scope=scope)
    return node.text.strip()

def uint(node,scope):
    x=plain(node,scope);require(x.isdecimal() and len(x)<=7,'geometry','Expected positive integer',node=node,scope=scope);v=int(x);require(v>0,'geometry','Nonpositive integer',node=node,scope=scope);return v

def field(node,tag,scope,default=None):
    child=exact_one(node,tag,scope,optional=default is not None);return plain(child,scope) if child is not None else default

def note_pitch(p,scope):
    allowed_children(p,{'step','alter','octave'},scope);step=field(p,'step',scope);oct=field(p,'octave',scope);alter=field(p,'alter',scope,'0')
    require(step in 'ABCDEFG' and len(step)==1 and oct in list('012345678') and alter in ('-2','-1','0','1','2'),'unsupported_pitch','Invalid/microtonal written pitch; explicit review required',node=p,scope=scope)
    accidental={'-2':'bb','-1':'b','0':'','1':'#','2':'##'}[alter];return step+accidental+oct

def display_notehead(node,scope):
    nh=exact_one(node,'notehead',scope,optional=True);return plain(nh,scope) if nh is not None else None

def parse_note(e,div,source_scope,all_ids):
    allowed_attrs(e,{'id'},source_scope)
    allowed_children(e,{'pitch','rest','unpitched','duration','voice','staff','lyric','notehead','type','dot','tie','notations'},source_scope)
    ident=e.get('id');require(valid_id(ident) and ident not in all_ids,'event_id','Missing or duplicate source XML note ID; no synthetic replacement',node=e,scope=source_scope);all_ids.add(ident)
    duration=Fraction(uint(exact_one(e,'duration',source_scope),source_scope),div)
    note_type=exact_one(e,'type',source_scope,optional=True)
    if note_type is not None:
        typ=plain(note_type,source_scope);base={'whole':Fraction(4),'half':Fraction(2),'quarter':Fraction(1),'eighth':Fraction(1,2),'16th':Fraction(1,4),'32nd':Fraction(1,8)}.get(typ)
        dots=len(e.findall('dot'));require(base is not None and dots<=2 and base*sum((Fraction(1,2**i) for i in range(dots+1)),Fraction(0))==duration,'duration_type','Written type/dots disagree with duration; no guess for tuplets',node=e,scope=source_scope)
    else:require(not e.findall('dot'),'duration_type','Dots without written type held',node=e,scope=source_scope)
    kinds=[k for k in ('pitch','rest','unpitched') if e.find(k) is not None]
    require(len(kinds)==1,'ambiguous_kind','Exactly one explicit pitch/rest/unpitched element is required; null pitch or x notehead alone insufficient',node=e,scope=source_scope)
    raw_kind=kinds[0];kind='note' if raw_kind=='pitch' else raw_kind;child=exact_one(e,raw_kind,source_scope);pitch=None;display=None
    if kind=='note':pitch=note_pitch(child,source_scope)
    elif kind=='unpitched':
        allowed_children(child,{'display-step','display-octave'},source_scope);ds=field(child,'display-step',source_scope);do=field(child,'display-octave',source_scope)
        require(ds in list('ABCDEFG') and do in list('012345678'),'display_unpitched','Unpitched display placement invalid; not convertible to MIDI',node=child,scope=source_scope);display={'step':ds,'octave':int(do)}
    else:require(not len(child),'unsupported_rest','Display-position/full-measure rest needs explicit review',node=child,scope=source_scope)
    lyric=exact_one(e,'lyric',source_scope,optional=True);lyric_text=syllabic=None
    if lyric is not None:
        allowed_children(lyric,{'text','syllabic'},source_scope);require(lyric.get('number','1')=='1','multiple_lyrics','Nonprimary lyric verse needs review',node=lyric,scope=source_scope);lyric_text=field(lyric,'text',source_scope);syllabic=field(lyric,'syllabic',source_scope,'single');require(syllabic in ('single','begin','middle','end'),'lyric','Unsupported syllabic marking',node=lyric,scope=source_scope)
    tie=[]
    for t in e.findall('tie'):
        require(t.get('type') in ('start','stop') and t.get('type') not in tie,'unsupported_tie','Unsupported/duplicate tie marking',node=t,scope=source_scope);tie.append(t.get('type'))
    notations=exact_one(e,'notations',source_scope,optional=True);other=None;notated_ties=[]
    if notations is not None:
        allowed_children(notations,{'tied','other-notation'},source_scope)
        for t in notations.findall('tied'):
            require(t.get('type') in ('start','stop') and t.get('type') not in notated_ties,'unsupported_tie','Unsupported tied marking',node=t,scope=source_scope);notated_ties.append(t.get('type'))
        if notated_ties:require(set(notated_ties)==set(tie),'tie_conflict','Sound/notation tie disagreement',node=notations,scope=source_scope)
        ot=exact_one(notations,'other-notation',source_scope,optional=True)
        if ot is not None:
            word=plain(ot,source_scope).casefold();require(ot.get('type')=='single' and word in TECH,'unsupported_technique_marking','Only explicit single whisper/shout marking supported; no dynamics inference',node=ot,scope=source_scope);other={'technique':TECH[word],'sha':fragment_sha(ot),'fragment':fragment(ot)}
    require(not(kind!='note' and tie),'unsupported_tie','Unpitched/rest tie needs separate source verification',node=e,scope=source_scope)
    require(not(kind=='rest' and (lyric is not None or other is not None)),'rest_data','True rest cannot contain lyric/technique',node=e,scope=source_scope)
    require(not(kind=='note' and other is not None),'pitched_technique','Pitched explicit whisper/shout is a distinct unresolved technique, not unpitched',node=e,scope=source_scope)
    return {'event_id':ident,'kind':kind,'pitch':pitch,'lyric':lyric_text,'syllabic':syllabic,'tie_start':'start' in tie,'tie_stop':'stop' in tie,'duration_q':qpair(duration),'display_unpitched':display,'notehead':display_notehead(e,source_scope),'direct_mark':other,'xml_fragment_sha':fragment_sha(e),'xml_fragment':fragment(e)},duration

def parse(raw,lanes):
    root=root_xml(raw);allowed_children(root,{'part-list','part','work','movement-title','identification'},None)
    part_list=exact_one(root,'part-list',None);allowed_children(part_list,{'score-part'},None)
    declared=[]
    for p in part_list.findall('score-part'):
        allowed_attrs(p,{'id'},None);allowed_children(p,{'part-name'},None);pid=p.get('id');require(valid_id(pid) and pid not in declared,'source_part','Duplicate/missing declared part',node=p);declared.append(pid)
    by_source={};render_parts=set()
    require(type(lanes) is list and lanes,'lane_review','Missing reviewed lane map')
    for lane in lanes:
        require(shape(lane,'lane part source_part source_staff source_voice') and valid_id(lane['lane']) and lane['part'] in PARTS and lane['part'] not in render_parts and valid_id(lane['source_part']) and lane['source_part'] not in by_source and all(valid_id(lane[k]) for k in ('source_staff','source_voice')),'lane_review','Invalid or ambiguous reviewed one-to-one part map (divisi/chords hold)')
        by_source[lane['source_part']]=lane;render_parts.add(lane['part'])
    require(set(declared)==set(by_source),'source_part','Reviewed part map differs from declared part list')
    seen=set();all_ids=set();markers={};events=[];bars_ref=None
    for part in root.findall('part'):
        pid=part.get('id');require(pid in by_source and pid not in seen,'source_part','Missing/duplicate/foreign source part',node=part);seen.add(pid);lane=by_source[pid];allowed_children(part,{'measure'},lane)
        bars=[];div=None;nominal=None;absolute=Fraction();previous_bar=None
        for m in part.findall('measure'):
            allowed_attrs(m,{'number'},lane);number=m.get('number','');require(number.isdecimal() and len(number)<=4,'bar_scope','Nonnumeric or unsupported printed bar',node=m,scope=lane);bar=int(number);require(previous_bar is None or bar==previous_bar+1,'bar_scope','Missing/repeated/noncontiguous bar',node=m,scope=lane);previous_bar=bar
            scope={**lane,'bar':bar};allowed_children(m,{'attributes','direction','note'},scope);cur=Fraction();index=0
            for child in m:
                if child.tag=='attributes':
                    require(cur==0,'midbar_attributes','Mid-bar attributes require timing/source review',node=child,scope=scope);allowed_children(child,{'divisions','time'},scope)
                    d=exact_one(child,'divisions',scope,optional=True)
                    if d is not None:div=uint(d,scope)
                    t=exact_one(child,'time',scope,optional=True)
                    if t is not None:
                        allowed_children(t,{'beats','beat-type'},scope);nominal=Fraction(uint(exact_one(t,'beats',scope),scope)*4,uint(exact_one(t,'beat-type',scope),scope))
                elif child.tag=='direction':
                    # Textual markings are explicit, not applied until matching
                    # independent scope receipts are verified below.
                    allowed_attrs(child,{'id','placement'},scope);allowed_children(child,{'direction-type','staff','voice'},scope)
                    dt=exact_one(child,'direction-type',scope);allowed_children(dt,{'words'},scope);w=exact_one(dt,'words',scope);word=plain(w,scope).casefold();require(word in (*TECH,'normal voice'),'unsupported_direction','Unsupported direction/dynamics; retain source and do not infer technique',node=child,scope=scope)
                    ident=child.get('id');require(valid_id(ident) and ident not in all_ids,'marker_id','Missing or duplicate XML direction ID',node=child,scope=scope);all_ids.add(ident)
                    require(field(child,'staff',scope,lane['source_staff'])==lane['source_staff'] and field(child,'voice',scope,lane['source_voice'])==lane['source_voice'],'marker_scope','Direction applies to another reviewed lane',node=child,scope=scope)
                    markers[ident]={'marker_id':ident,'lane':lane['lane'],'part':lane['part'],'source_part':pid,'source_staff':lane['source_staff'],'source_voice':lane['source_voice'],'bar':bar,'offset_q':qpair(cur),'absolute_q':qpair(absolute+cur),'word':word,'sha':fragment_sha(child),'fragment':fragment(child)}
                else:
                    require(div is not None and nominal is not None,'missing_geometry','Missing initial divisions or time signature',node=child,scope=scope)
                    require(field(child,'staff',scope,'1')==lane['source_staff'] and field(child,'voice',scope,'1')==lane['source_voice'],'lane_scope','XML note belongs to a different reviewed staff/voice',node=child,scope=scope)
                    n,dur=parse_note(child,div,{**scope,'index':index},all_ids);events.append({**n,'lane':lane['lane'],'part':lane['part'],'source_part':pid,'bar':bar,'index':index,'onset_q':qpair(cur),'absolute_q':qpair(absolute+cur)});cur+=dur;index+=1
            require(nominal is not None and cur==nominal and index>0,'bar_geometry','Incomplete/overfull source bar: pickup, omitted rests or repeats need explicit review',node=m,scope=scope);bars.append({'bar':bar,'quarters':qpair(nominal)});absolute+=cur
        require(bars,'bar_scope','Empty source part',node=part,scope=lane)
        if bars_ref is None:bars_ref=bars
        else:require(bars==bars_ref,'crossbar_scope','Part bar coverage/durations differ',node=part,scope=lane)
    require(seen==set(declared),'source_part','Missing/extra part in XML')
    # Tie links checked across bar boundaries before a typed canonical packet is emitted.
    for lane in lanes:
        previous=None
        for e in (x for x in events if x['lane']==lane['lane']):
            require(e['tie_stop']==bool(previous and previous['tie_start']) and (not e['tie_stop'] or e['kind']=='note' and e['pitch']==previous['pitch']),'broken_tie','Unsupported dangling/broken tie in source lane',node=ET.fromstring(e['xml_fragment']),scope={'event_id':e['event_id'],'lane':e['lane'],'bar':e['bar']})
            previous=e
        require(previous is not None and not previous['tie_start'],'broken_tie','Unresolved final source tie',node=ET.fromstring(previous['xml_fragment']) if previous else None,scope=lane)
    return events,markers,bars_ref

def f(q):return Fraction(*q)
def scope_hash(source_sha,scope,start,end):return digest({'source_sha':source_sha,'reviewed_scope':scope,'start_marker_sha':start['sha'],'end_marker_sha':end['sha']})
def direct_scope_hash(source_sha,event_id,lane,marking_sha):return digest({'source_sha':source_sha,'event_id':event_id,'lane':lane,'direct_marking_sha':marking_sha})


def assign_scopes(events,markers,scopes,source_sha):
    require(type(scopes) is list,'scope_review','Explicit reviewed direction scopes list required'); by_event={};used=set();ids=set();ranges={}
    for s in scopes:
        require(shape(s,'scope_id lane part start_marker end_marker technique event_ids') and valid_id(s['scope_id']) and s['scope_id'] not in ids and s['technique'] in TECH.values(),'scope_review','Invalid reviewed direction scope');ids.add(s['scope_id'])
        start=markers.get(s['start_marker']);end=markers.get(s['end_marker']);require(start and end and s['start_marker'] not in used and s['end_marker'] not in used,'scope_review','Missing or repeated source scope boundary marker')
        require(start['lane']==end['lane']==s['lane'] and start['part']==end['part']==s['part'] and TECH.get(start['word'])==s['technique'] and end['word']=='normal voice','scope_review','Marker technique or reviewed scope/part disagrees with source')
        a,z=f(start['absolute_q']),f(end['absolute_q']);require(a<z,'scope_review','Invalid crossbar marker geometry')
        span=ranges.setdefault(s['lane'],[]);require(all(z<=p or a>=q for p,q in span),'scope_overlap','Overlapping reviewed technique scopes');span.append((a,z))
        selected=[]
        for e in events:
            if e['lane']!=s['lane']:continue
            p=f(e['absolute_q']);q=p+f(e['duration_q'])
            if q<=a or p>=z:continue
            require(a<=p<q<=z,'scope_mid_event','Scope boundary crosses a source event: no implicit technique split',scope={'event_id':e['event_id'],'bar':e['bar'],'lane':e['lane']})
            require(e['kind']!='note','pitched_technique','Scoped technique contains pitched source event; cannot turn it into speech',scope={'event_id':e['event_id'],'bar':e['bar'],'lane':e['lane']})
            if e['kind']=='unpitched':selected.append(e['event_id'])
        require(selected and s['event_ids']==selected,'scope_coverage','Reviewed scope IDs do not exactly cover explicitly unpitched XML events; rests excluded')
        for i in selected:
            require(i not in by_event,'scope_overlap','Source event assigned twice')
            by_event[i]={'technique':s['technique'],'sha':start['sha'],'scope_sha':scope_hash(source_sha,s,start,end),'scope_id':s['scope_id']}
        used.update((s['start_marker'],s['end_marker']))
    if used!=set(markers):
        m=markers[next(iter(set(markers)-used))]
        raise Hold('unresolved_direction','Every explicit direction requires a reviewed scope; no implicit direction application',node=ET.fromstring(m['fragment']),scope={'marker_id':m['marker_id'],'lane':m['lane'],'bar':m['bar']})
    return by_event


def verify_and_adapt(raw,reviews,locks):
    """Returns a verified canonical packet or one precise hold. No partial canonical on failure."""
    try:
        require(bytes_sha(raw)==locks.source_sha,'source_lock','Source bytes differ from trusted persisted digest')
        require(type(reviews) is list and len(reviews)==2 and {digest(x) for x in reviews}==set(locks.review_shas),'review_lock','Independent review receipts differ from expected locks')
        seen=set()
        for r in reviews:
            require(shape(r,'format source_sha synthetic_fixture rights_verified reviewer method lanes source_events scope_reviews expected_canonical_sha') and r['format']=='ueben-experimental-musicxml-review-1' and r['source_sha']==locks.source_sha and r['expected_canonical_sha']==locks.expected_canonical_sha and r['synthetic_fixture'] is True and r['rights_verified'] is True and r['method']=='independent-source-review' and valid_id(r['reviewer']) and r['reviewer'] not in seen,'review_scope','Synthetic-only reviewed source/identity/rights or expected canonical lock invalid');seen.add(r['reviewer'])
        r1,r2=reviews;require(all(r1[k]==r2[k] for k in ('lanes','source_events','scope_reviews')),'review_disagreement','Independent source reviews disagree on exact event/marking/part scope')
        ev,markers,bars=parse(raw,r1['lanes']);scoped=assign_scopes(ev,markers,r1['scope_reviews'],locks.source_sha)
        expected=r1['source_events'];require(type(expected) is list and len(expected)==len(ev),'review_coverage','Source review omitted/added events')
        result=[];evidence=[]
        for e,review in zip(ev,expected):
            fields='event_id lane part bar index onset_q duration_q kind pitch lyric syllabic tie_start tie_stop'.split();base={k:e[k] for k in fields}
            require(shape(review,' '.join(fields)+' technique marking crop_sha') and all(base[k]==review[k] for k in fields) and review['crop_sha']==e['xml_fragment_sha'],'review_event_mismatch','Reviewed event ID, geometry, type, pitch, lyric, ties or crop evidence disagrees with actual XML',scope={'event_id':e['event_id'],'lane':e['lane'],'bar':e['bar']})
            tech=None;mark=None;d=e['direct_mark'];sc=scoped.get(e['event_id'])
            if e['kind']=='unpitched':
                require(bool(d)!=bool(sc),'unresolved_unpitched','Unpitched XML event requires exactly one explicit same-event marking or reviewed direction scope; absent/conflicting marking held',node=ET.fromstring(e['xml_fragment']),scope={'event_id':e['event_id'],'lane':e['lane'],'bar':e['bar']})
                proof=sc if sc else {'technique':d['technique'],'sha':d['sha'],'scope_sha':direct_scope_hash(locks.source_sha,e['event_id'],e['lane'],d['sha'])}
                tech=proof['technique'];mark=review['marking'];require(shape(mark,'marking_sha scope_evidence_sha technique anchor_kind anchor_offset_q policy sustain_end_offset_q release_policy') and mark['marking_sha']==proof['sha'] and mark['scope_evidence_sha']==proof['scope_sha'] and mark['technique']==tech and review['technique']==tech,'review_marking_mismatch','Reviewed explicit technique or source marking/scope evidence disagrees with XML',scope={'event_id':e['event_id'],'lane':e['lane'],'bar':e['bar']})
            else:require(review['technique'] is None and review['marking'] is None,'unpitched_inference','Pitched/rest source must not acquire inferred technique')
            result.append({**base,'technique':tech,'marking':mark,'crop_sha':e['xml_fragment_sha']});evidence.append({'event_id':e['event_id'],'xml_fragment_sha':e['xml_fragment_sha'],'xml_fragment':e['xml_fragment'],'display_unpitched':e['display_unpitched'],'notehead':e['notehead'],'direct_mark':e['direct_mark'],'scope_id':sc.get('scope_id') if sc else None})
        canonical={'format':'ueben-experimental-technique-canonical-1','source_sha':locks.source_sha,'synthetic_fixture':True,'rights_verified':True,'lanes':r1['lanes'],'bars':bars,'events':result}
        require(digest(canonical)==locks.expected_canonical_sha,'canonical_lock','Typed actual XML canonical digest differs from independently reviewed expected canonical')
        return {'format':'ueben-experimental-musicxml-adapter-result-1','status':'verified_synthetic_only','source_sha':locks.source_sha,'canonical_sha':digest(canonical),'canonical':canonical,'source_evidence':evidence,'direction_markers':list(markers.values()),'publication_allowed':False,'holds':[]}
    except Hold as exc:
        return {'format':'ueben-experimental-musicxml-adapter-result-1','status':'held_no_canonical','source_sha':locks.source_sha,'canonical':None,'publication_allowed':False,'holds':[exc.issue]}
