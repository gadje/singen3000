"""Original synthetic MusicXML with explicit reviewed speech timing and technical tone slots.
No external score, no original composition or real musical passage reproduced.
"""
from pathlib import Path
import sys,copy,json,xml.etree.ElementTree as ET
from fractions import Fraction
ROOT=Path(__file__).parent
for dep in (ROOT/'source_dependencies', ROOT.parent/'unpitched-sidecar'):
    if dep.exists():sys.path.insert(0,str(dep))
import musicxml_technique_adapter as mx
import technique_contract as contract

DIV=43;TOTAL=172
LANES=[{'lane':'L-S','part':'S','source_part':'P1','source_staff':'1','source_voice':'1'}, {'lane':'L-B','part':'B','source_part':'P2','source_staff':'1','source_voice':'1'}, {'lane':'L-A','part':'A','source_part':'P3','source_staff':'1','source_voice':'1'}]
# Entirely original speech syllables from prior accepted private timing audition.
# Tuples carry event ID, lane, exact source interval, kind, pitch/lyric,
# reviewed attack frame and exact separately reviewed direct phones in source frames.
EVENTS=[
 ('S-0','L-S',0,19,'unpitched','pɑ',3,[('p',3,5),('ɑ',5,11)],'speech_whisper'),
 ('S-1','L-S',19,36,'unpitched','tu',19,[('t',19,24),('u',24,29)],'speech_whisper'),
 ('S-2','L-S',36,84,'unpitched','kɛ',36,[('k',36,40),('ɛ',40,51)],'speech_whisper'),
 ('S-3','L-S',84,105,'rest',None,None,[],None),
 ('S-4','L-S',105,125,'unpitched','mɔ',110,[('m',110,112),('ɔ',112,116)],'speech_whisper'),
 ('S-5','L-S',125,142,'unpitched','nɪ',125,[('n',125,128),('ɪ',128,137)],'speech_whisper'),
 ('S-6','L-S',142,172,'unpitched','ʃa',142,[('ʃ',142,146),('a',146,153)],'speech_whisper'),
 # Same isolated test tone both sides, not DiffSinger or a musical composition.
 ('B-0','L-B',0,84,'note','A3',None,[],None),('B-1','L-B',84,105,'rest',None,None,[],None),('B-2','L-B',105,172,'note','A3',None,[],None),
 # Placeholder shout is explicitly written, but blocked and never produces PCM.
 ('A-0','L-A',0,43,'unpitched','sa',5,[('s',5,10),('a',10,20)],'speech_shout'),('A-1','L-A',43,172,'rest',None,None,[],None)]
SPEECH_PHRASES=[('whisper-one',['S-0','S-1','S-2'],0,84,3,33),('whisper-two',['S-4','S-5','S-6'],105,172,5,19)]

def q(frame):
    z=Fraction(frame,DIV);return [z.numerator,z.denominator]
def append(parent,tag,text=None,**attrs):
    n=ET.SubElement(parent,tag,{k:str(v) for k,v in attrs.items()});n.text=str(text) if text is not None else None;return n

def marker(parent,id_,word):
    n=append(parent,'direction',id=id_);dt=append(n,'direction-type');append(dt,'words',word);append(n,'voice',1);append(n,'staff',1);return n

def source_fixture():
    doc=ET.Element('score-partwise',version='4.0');pl=append(doc,'part-list')
    for lane in LANES:
        d=append(pl,'score-part',id=lane['source_part']);append(d,'part-name',lane['part'])
    notes={};marks={};direct={}
    for lane in LANES:
        part=append(doc,'part',id=lane['source_part']);m=append(part,'measure',number=1);a=append(m,'attributes');append(a,'divisions',DIV);t=append(a,'time');append(t,'beats',4);append(t,'beat-type',4)
        for id_,ln,start,end,kind,label,attack,phones,tech in EVENTS:
            if ln!=lane['lane']:continue
            if id_=='S-0':marks['W1-start']=marker(m,'W1-start','whisper')
            if id_=='S-3':marks['W1-end']=marker(m,'W1-end','normal voice')
            if id_=='S-4':marks['W2-start']=marker(m,'W2-start','whisper')
            n=append(m,'note',id=id_);notes[id_]=n
            if kind=='note':
                p=append(n,'pitch');append(p,'step',label[0]);append(p,'octave',label[-1])
            elif kind=='rest':append(n,'rest')
            else:
                u=append(n,'unpitched');append(u,'display-step','C');append(u,'display-octave',4)
            append(n,'duration',end-start);append(n,'voice',1)
            if kind=='unpitched':append(n,'notehead','x')
            append(n,'staff',1)
            if tech=='speech_shout':
                nt=append(n,'notations');direct[id_]=append(nt,'other-notation','shout',type='single')
            if kind=='unpitched':
                l=append(n,'lyric',number=1);append(l,'syllabic','single');append(l,'text',label)
            if id_=='S-6':marks['W2-end']=marker(m,'W2-end','normal voice')
    raw=ET.tostring(doc,encoding='utf-8',xml_declaration=True,short_empty_elements=True)
    source=mx.bytes_sha(raw);scopes=[{'scope_id':'source-whisper-one','lane':'L-S','part':'S','start_marker':'W1-start','end_marker':'W1-end','technique':'speech_whisper','event_ids':SPEECH_PHRASES[0][1]},{'scope_id':'source-whisper-two','lane':'L-S','part':'S','start_marker':'W2-start','end_marker':'W2-end','technique':'speech_whisper','event_ids':SPEECH_PHRASES[1][1]}];scopes_by_event={i:s for s in scopes for i in s['event_ids']}
    expected=[];ix={x['lane']:0 for x in LANES};timed=[];phone_realizations=[];grid={0,TOTAL}
    for id_,ln,start,end,kind,label,attack,phones,tech in EVENTS:
        part=next(x['part'] for x in LANES if x['lane']==ln);i=ix[ln];ix[ln]+=1;mark=None
        if tech=='speech_whisper':
            scope=scopes_by_event[id_];s={'sha':mx.fragment_sha(marks[scope['start_marker']])};e={'sha':mx.fragment_sha(marks[scope['end_marker']])};mark_sha=s['sha'];scope_sha=mx.scope_hash(source,scope,s,e)
        elif tech=='speech_shout':mark_sha=mx.fragment_sha(direct[id_]);scope_sha=mx.direct_scope_hash(source,id_,ln,mark_sha)
        if tech:mark={'marking_sha':mark_sha,'scope_evidence_sha':scope_sha,'technique':tech,'anchor_kind':'initial_phone','anchor_offset_q':q(attack-start),'policy':'attack_only','sustain_end_offset_q':None,'release_policy':'allow_release_before_written_end'}
        expected.append({'event_id':id_,'lane':ln,'part':part,'bar':1,'index':i,'onset_q':q(start),'duration_q':q(end-start),'kind':kind,'pitch':label if kind=='note' else None,'lyric':label if kind=='unpitched' else None,'syllabic':'single' if kind=='unpitched' else None,'tie_start':False,'tie_stop':False,'technique':tech,'marking':mark,'crop_sha':mx.fragment_sha(notes[id_])})
        timed.append({'event_id':id_,'lane':ln,'part':part,'bar':1,'onset_q':q(start),'duration_q':q(end-start),'start_frame':start,'end_frame':end,'anchor_q':q(attack) if tech else None,'anchor_frame':attack if tech else None,'sustain_until_q':None,'sustain_until_frame':None});grid.update((start,end))
        if tech:
            grid.add(attack);profile_id=contract.WHISPER_PROFILE if tech=='speech_whisper' else contract.SHOUT_PLACEHOLDER
            phone_realizations.append({'event_id':id_,'lane':ln,'part':part,'bar':1,'profile_id':profile_id,'review_evidence_sha':contract.digest({'original-reviewed-nonce-phones':id_,'phones':phones,'source_sha':source}),'phones':[{'phone':p,'start_frame':a,'end_frame':z,'role':'nucleus' if j==1 else 'consonant'} for j,(p,a,z) in enumerate(phones)],'nucleus_index':1,'release_end_frame':phones[-1][2]})
    c={'format':'ueben-experimental-technique-canonical-1','source_sha':source,'synthetic_fixture':True,'rights_verified':True,'lanes':copy.deepcopy(LANES),'bars':[{'bar':1,'quarters':[4,1]}],'events':expected};cs=contract.digest(c)
    reviews=[{'format':'ueben-experimental-musicxml-review-1','source_sha':source,'synthetic_fixture':True,'rights_verified':True,'reviewer':s,'method':'independent-source-review','lanes':copy.deepcopy(LANES),'source_events':copy.deepcopy(expected),'scope_reviews':copy.deepcopy(scopes),'expected_canonical_sha':cs} for s in ('synthetic-source-reader-1','synthetic-source-reader-2')];locks=mx.AdapterLocks(source,tuple(mx.digest(x) for x in reviews),cs)
    packet=mx.verify_and_adapt(raw,reviews,locks)
    if packet['status']!='verified_synthetic_only' or packet['canonical']!=c:raise ValueError(f'Typed source adapter held: {packet}')
    normalized=[{'format':'ueben-experimental-independent-notation-review-1','source_sha':source,'synthetic_fixture':True,'reviewer':r['reviewer'],'method':'independent-source-review','reviewed_canonical_sha':cs,'events':copy.deepcopy(r['source_events'])} for r in reviews]
    timing={'format':'ueben-experimental-reviewed-grid-1','source_sha':source,'canonical_sha':cs,'sample_rate':44100,'hop_size':512,'bars':[{'bar':1,'start_frame':0,'end_frame':TOTAL}],'grid_points':[{'bar':1,'quarter':q(k),'frame':k} for k in sorted(grid)],'events':timed}
    # Model inventory exact pinned copy from prior prototype, not inferred from text.
    inv_path=next(x for x in (ROOT/'source_dependencies/tiny-whisper-ipa-inventory.json',ROOT.parent/'unpitched-sidecar/tiny-whisper-ipa-inventory.json') if x.exists());inv=json.loads(inv_path.read_text());normal=contract.digest('synthetic technical pitched A3 test tone placeholder, no DiffSinger or production profile change');shout=['s','a']
    base={'publication':False,'min_phone_frames':2,'min_lead_frames':3,'min_tail_frames':4,'max_context_frames':50,'max_phrase_frames':200}
    profile={'format':'ueben-experimental-technique-profiles-1','normal_profile_sha':normal,'synthetic_fixture':True,'profiles':[dict(base,profile_id=contract.WHISPER_PROFILE,technique='speech_whisper',backend='tiny-tts',status='listening-approved-experimental',experimental_render=True,inventory=inv,inventory_sha=contract.digest(inv),model_sha=contract.NATIVE_WHISPER_SHA,vocoder_sha=contract.NATIVE_WHISPER_VOC_SHA),dict(base,profile_id=contract.SHOUT_PLACEHOLDER,technique='speech_shout',backend='placeholder',status='placeholder-blocked',experimental_render=False,inventory=shout,inventory_sha=contract.digest(shout),model_sha=None,vocoder_sha=None)]}
    realization={'format':'ueben-experimental-reviewed-phoneme-realization-1','source_sha':source,'canonical_sha':cs,'timing_sha':contract.digest(timing),'profiles_sha':contract.digest(profile),'review_method':'explicit-independent-phoneme-timing-review','synthetic_fixture':True,'event_phones':phone_realizations,'phrases':[{'phrase_id':name,'lane':'L-S','part':'S','profile_id':contract.WHISPER_PROFILE,'event_ids':ids,'start_frame':a,'end_frame':z,'lead_frames':lead,'tail_frames':tail} for name,ids,a,z,lead,tail in SPEECH_PHRASES]+[{'phrase_id':'shout-held','lane':'L-A','part':'A','profile_id':contract.SHOUT_PLACEHOLDER,'event_ids':['A-0'],'start_frame':0,'end_frame':43,'lead_frames':5,'tail_frames':23}]}
    sl=contract.TrustedLocks(source,cs,tuple(contract.digest(x) for x in normalized),contract.digest(timing),contract.digest(profile),contract.digest(realization),normal)
    sidecar=contract.compile_sidecar(raw,packet['canonical'],normalized,timing,profile,realization,sl)
    return raw,packet,reviews,locks,timing,profile,realization,sl,sidecar

if __name__=='__main__':
    raw,packet,reviews,locks,timing,profile,realization,sl,sidecar=source_fixture();(ROOT/'original-technical-speech-fixture.musicxml').write_bytes(raw);(ROOT/'source-receipts.json').write_text(json.dumps({'adapter':packet,'reviews':reviews,'adapter_locks':vars(locks),'timing':timing,'profile':profile,'realization':realization,'sidecar_locks':vars(sl)},ensure_ascii=False,indent=2));(ROOT/'mixed-technique-sidecar.json').write_text(json.dumps(sidecar,ensure_ascii=False,indent=2));(ROOT/'trusted-fixture-locks.json').write_text(json.dumps({'source_sha':packet['source_sha'],'adapter_review_shas':list(locks.review_shas),'expected_canonical_sha':locks.expected_canonical_sha,'sidecar_locks':vars(sl),'sidecar_sha':contract.digest(sidecar)},ensure_ascii=False,indent=2));print(json.dumps({'source_sha':packet['source_sha'],'canonical_sha':packet['canonical_sha'],'sidecar_sha':contract.digest(sidecar),'events':len(sidecar['full_event_ledger']),'holds':sidecar['holds'],'frames':sidecar['frames_total'],'publication':sidecar['publication_allowed']},indent=2))
