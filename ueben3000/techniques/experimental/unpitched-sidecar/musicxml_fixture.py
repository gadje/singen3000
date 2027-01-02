"""Original synthetic XML and placeholder reviewed ledger.
Fixture review expectations are authored event declarations, not parser output.
The prior synthetic sidecar fixture supplies those original invented events.
No claim that placeholder test labels are actual human/AI independent reviewers.
"""
from copy import deepcopy
from pathlib import Path
import sys,xml.etree.ElementTree as ET
from musicxml_technique_adapter import *
ROOT=Path(__file__).parent
import synthetic_fixture as old
import technique_contract as contract

def append(parent,name,text=None,**attrib):
    n=ET.SubElement(parent,name,{k:str(v) for k,v in attrib.items()})
    if text is not None:n.text=str(text)
    return n

def marker(measure,id_,word):
    d=append(measure,'direction',id=id_);dt=append(d,'direction-type');append(dt,'words',word);append(d,'voice','1');append(d,'staff','1')
    return d

def create_xml(c):
    root=ET.Element('score-partwise',version='4.0');pl=append(root,'part-list')
    for lane in c['lanes']:
        d=append(pl,'score-part',id=lane['source_part']);append(d,'part-name',lane['part'])
    xml_events={};markers={};direct={}
    for lane in c['lanes']:
        part=append(root,'part',id=lane['source_part']);name=lane['lane']
        for b in c['bars']:
            bar=b['bar'];m=append(part,'measure',number=bar)
            if bar==c['bars'][0]['bar']:
                a=append(m,'attributes');append(a,'divisions',5);t=append(a,'time');append(t,'beats',4);append(t,'beat-type',4)
            for e in c['events']:
                if e['lane']!=name or e['bar']!=bar:continue
                if e['event_id']=='L-S-1-2':markers['S-whisper-start']=marker(m,'S-whisper-start','whisper')
                if e['event_id']=='L-S-2-2':markers['S-whisper-end']=marker(m,'S-whisper-end','normal voice')
                note=append(m,'note',id=e['event_id']);xml_events[e['event_id']]=note
                if e['kind']=='note':
                    p=append(note,'pitch');append(p,'step',e['pitch'][0]);append(p,'octave',e['pitch'][-1])
                elif e['kind']=='rest':append(note,'rest')
                else:
                    u=append(note,'unpitched');append(u,'display-step','C');append(u,'display-octave',4)
                append(note,'duration',int(Fraction(*e['duration_q'])*5));append(note,'voice','1');append(note,'type','quarter' if e['duration_q']==[1,1] else 'half')
                if e['kind']=='unpitched':append(note,'notehead','x')
                append(note,'staff','1')
                if e['event_id']=='L-B-2-0':
                    nt=append(note,'notations');direct[e['event_id']]=append(nt,'other-notation','shout',type='single')
                if e['lyric'] is not None:
                    l=append(note,'lyric',number='1');append(l,'syllabic',e['syllabic']);append(l,'text',e['lyric'])
    # Compact serialization preserves the exact fragment digest convention.
    raw=ET.tostring(root,encoding='utf-8',xml_declaration=True,short_empty_elements=True)
    return raw,xml_events,markers,direct

def fixture(scope_rest=False):
    prior=old.fixture();_,c,_,t,p,real=prior;c=deepcopy(c)
    if scope_rest:
        # Original variant: a true rest is explicitly written within the reviewed whisper scope.
        event=next(e for e in c['events'] if e['event_id']=='L-S-2-0');event.update(kind='rest',lyric=None,syllabic=None,technique=None,marking=None)
    raw,xml_events,markers,direct=create_xml(c);source_sha=bytes_sha(raw);c['source_sha']=source_sha
    scope={'scope_id':'whisper-scoped-across-bars','lane':'L-S','part':'S','start_marker':'S-whisper-start','end_marker':'S-whisper-end','technique':'speech_whisper','event_ids':['L-S-1-2','L-S-1-3','L-S-2-0','L-S-2-1']}
    if scope_rest:scope['event_ids'].remove('L-S-2-0')
    for e in c['events']:
        id_=e['event_id'];e['crop_sha']=fragment_sha(xml_events[id_])
        if e['technique']=='speech_whisper':
            marker_sha=fragment_sha(markers['S-whisper-start']);scope_sha=scope_hash(source_sha,scope,{'sha':marker_sha},{'sha':fragment_sha(markers['S-whisper-end'])});e['marking']['marking_sha']=marker_sha;e['marking']['scope_evidence_sha']=scope_sha
        elif e['technique']=='speech_shout':
            marker_sha=fragment_sha(direct[id_]);e['marking']['marking_sha']=marker_sha;e['marking']['scope_evidence_sha']=direct_scope_hash(source_sha,id_,e['lane'],marker_sha)
    canonical_sha=digest(c);reviews=[{'format':'ueben-experimental-musicxml-review-1','source_sha':source_sha,'synthetic_fixture':True,'rights_verified':True,'reviewer':name,'method':'independent-source-review','lanes':deepcopy(c['lanes']),'source_events':deepcopy(c['events']),'scope_reviews':[deepcopy(scope)],'expected_canonical_sha':canonical_sha} for name in ('fixture-reader-A','fixture-reader-B')]
    locks=AdapterLocks(source_sha,tuple(digest(r) for r in reviews),canonical_sha)
    return raw,reviews,locks,c,deepcopy(t),deepcopy(p),deepcopy(real)

def bridge(packet,reviews,expected,t,p,r,source):
    if packet['status']!='verified_synthetic_only' or packet['canonical']!=expected:raise ValueError('Adapter held or did not match independent source declaration')
    c=packet['canonical'];source_sha=packet['source_sha'];cs=packet['canonical_sha']
    # Synthetic test only: the transformed receipts remain distinct and bound to
    # their identical independently declared source-event lists. Real pipeline
    # obtains receipt locks from trusted persisted verifier stage, not this code.
    sr=[{'format':'ueben-experimental-independent-notation-review-1','source_sha':source_sha,'synthetic_fixture':True,'reviewer':rv['reviewer'],'method':'independent-source-review','reviewed_canonical_sha':cs,'events':deepcopy(rv['source_events'])} for rv in reviews]
    t['source_sha']=source_sha;t['canonical_sha']=cs;r['source_sha']=source_sha;r['canonical_sha']=cs;r['timing_sha']=contract.digest(t);r['profiles_sha']=contract.digest(p)
    lk=contract.TrustedLocks(source_sha,cs,tuple(contract.digest(x) for x in sr),contract.digest(t),contract.digest(p),contract.digest(r),p['normal_profile_sha'])
    return contract.compile_sidecar(source,c,sr,t,p,r,lk)

if __name__=='__main__':
    raw,reviews,locks,c,t,p,r=fixture();packet=verify_and_adapt(raw,reviews,locks);sidecar=bridge(packet,reviews,c,t,p,r,raw)
    (ROOT/'original-synthetic-fixture.musicxml').write_bytes(raw);(ROOT/'synthetic-xml-review-receipts.json').write_text(json.dumps({'reviews':reviews,'locks':vars(locks)},ensure_ascii=False,indent=2));(ROOT/'synthetic-adapter-result.json').write_text(json.dumps(packet,ensure_ascii=False,indent=2));(ROOT/'synthetic-xml-sidecar.json').write_text(json.dumps(sidecar,ensure_ascii=False,indent=2))
    print(json.dumps({'status':packet['status'],'canonical_sha':packet['canonical_sha'],'source_sha':packet['source_sha'],'event_count':len(packet['canonical']['events']),'note_count':len(sidecar['normal_note_event_ids']),'true_rest_count':len(sidecar['true_rests']),'unpitched_count':sum(len(x['event_ids']) for x in sidecar['phrases']),'holds':sidecar['holds'],'publication_allowed':sidecar['publication_allowed']},indent=2))
