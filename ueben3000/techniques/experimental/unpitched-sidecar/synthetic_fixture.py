"""Wholly original synthetic reviewed source event ledger for contract tests.
These are placeholder test receipts, not proof of actual independent score review.
"""
from copy import deepcopy
from pathlib import Path
from technique_contract import *

ROOT=Path(__file__).parent
EVIDENCE=digest({'synthetic_crop':'original test-only notation'})
def make_event(lane,part,bar,index,on,dur,kind,pitch=None,lyric=None,tech=None,offset=None,policy='attack_only',tie_start=False,tie_stop=False):
    mark=None
    if kind=='unpitched':mark={'marking_sha':digest({'original_marking':tech,'location':[lane,bar,index]}),'scope_evidence_sha':EVIDENCE,'technique':tech,'anchor_kind':'initial_phone','anchor_offset_q':offset or [0,1],'policy':policy,'sustain_end_offset_q':[dur,1] if policy=='sustained' else None,'release_policy':'sustain_until_written_end' if policy=='sustained' else 'allow_release_before_written_end'}
    return {'event_id':f'{lane}-{bar}-{index}','lane':lane,'part':part,'bar':bar,'index':index,'onset_q':[on,1],'duration_q':[dur,1],'kind':kind,'pitch':pitch,'lyric':lyric,'syllabic':'single' if lyric else None,'tie_start':tie_start,'tie_stop':tie_stop,'technique':tech,'marking':mark,'crop_sha':EVIDENCE}

def fixture():
    # Synthetic source contains original isolated notation-event data, not a protected score.
    ev=[make_event('L-S','S',1,0,0,1,'note','C4','ah'),make_event('L-S','S',1,1,1,1,'rest'),
        make_event('L-S','S',1,2,2,1,'unpitched',lyric='pɑ',tech='speech_whisper',offset=[1,5]),make_event('L-S','S',1,3,3,1,'unpitched',lyric='tu',tech='speech_whisper'),
        make_event('L-S','S',2,0,0,1,'unpitched',lyric='a',tech='speech_whisper',policy='sustained'),make_event('L-S','S',2,1,1,1,'unpitched',lyric='kɛ',tech='speech_whisper'),make_event('L-S','S',2,2,2,2,'rest'),
        make_event('L-B','B',1,0,0,2,'note','C3','ah'),make_event('L-B','B',1,1,2,2,'rest'),
        make_event('L-B','B',2,0,0,1,'unpitched',lyric='sa',tech='speech_shout',offset=[1,5]),make_event('L-B','B',2,1,1,1,'rest'),make_event('L-B','B',2,2,2,2,'note','F3','ah')]
    source=json.dumps({'synthetic_only':True,'notation_event_ledger':ev},ensure_ascii=False,sort_keys=True,separators=(',',':')).encode();source_sha=bytes_digest(source)
    c={'format':'ueben-experimental-technique-canonical-1','source_sha':source_sha,'synthetic_fixture':True,'rights_verified':True,'lanes':[{'lane':'L-S','part':'S','source_part':'P1','source_staff':'1','source_voice':'1'},{'lane':'L-B','part':'B','source_part':'P2','source_staff':'1','source_voice':'1'}],'bars':[{'bar':1,'quarters':[4,1]},{'bar':2,'quarters':[4,1]}],'events':deepcopy(ev)}
    reviews=[{'format':'ueben-experimental-independent-notation-review-1','source_sha':source_sha,'synthetic_fixture':True,'reviewer':reviewer,'method':'independent-source-review','reviewed_canonical_sha':digest(c),'events':deepcopy(ev)} for reviewer in ('test-review-A','test-review-B')]
    timing={'format':'ueben-experimental-reviewed-grid-1','source_sha':source_sha,'canonical_sha':digest(c),'sample_rate':SR,'hop_size':HOP,'bars':[{'bar':1,'start_frame':0,'end_frame':100},{'bar':2,'start_frame':100,'end_frame':200}],'grid_points':[],'events':[]}
    qset={1:{Fraction(0),Fraction(4)},2:{Fraction(0),Fraction(4)}}
    for e in ev:
        q=rat(e['onset_q']);d=rat(e['duration_q']);bar=e['bar'];qset[bar].update((q,q+d));a=100*(bar-1)+int(q*25);z=100*(bar-1)+int((q+d)*25)
        anc=rat(e['marking']['anchor_offset_q'])+q if e['marking'] else None
        if anc is not None:qset[bar].add(anc)
        sustain=q+rat(e['marking']['sustain_end_offset_q']) if e['marking'] and e['marking']['policy']=='sustained' else None
        if sustain is not None:qset[bar].add(sustain)
        timing['events'].append({**{k:e[k] for k in ('event_id','lane','part','bar','onset_q','duration_q')},'start_frame':a,'end_frame':z,'anchor_q':[anc.numerator,anc.denominator] if anc is not None else None,'anchor_frame':100*(bar-1)+int(anc*25) if anc is not None else None,'sustain_until_q':[sustain.numerator,sustain.denominator] if sustain is not None else None,'sustain_until_frame':100*(bar-1)+int(sustain*25) if sustain is not None else None})
    for bar,qs in qset.items():
        for q in sorted(qs):timing['grid_points'].append({'bar':bar,'quarter':[q.numerator,q.denominator],'frame':100*(bar-1)+int(q*25)})
    # Actual public model symbol inventory is pinned, but all context parameters below
    # are explicit placeholder assumptions restricted to synthetic isolated validation.
    inv=json.loads((ROOT/'tiny-whisper-ipa-inventory.json').read_text());shout_inv=['s','a']; normal=digest('synthetic ordinary-profile lock, not a production profile')
    profile={'format':'ueben-experimental-technique-profiles-1','normal_profile_sha':normal,'synthetic_fixture':True,'profiles':[{'profile_id':WHISPER_PROFILE,'technique':'speech_whisper','backend':'tiny-tts','status':'listening-approved-experimental','experimental_render':True,'publication':False,'inventory_sha':digest(inv),'inventory':inv,'model_sha':NATIVE_WHISPER_SHA,'vocoder_sha':NATIVE_WHISPER_VOC_SHA,'min_phone_frames':2,'min_lead_frames':3,'min_tail_frames':4,'max_context_frames':20,'max_phrase_frames':100}, {'profile_id':SHOUT_PLACEHOLDER,'technique':'speech_shout','backend':'placeholder','status':'placeholder-blocked','experimental_render':False,'publication':False,'inventory_sha':digest(shout_inv),'inventory':shout_inv,'model_sha':None,'vocoder_sha':None,'min_phone_frames':2,'min_lead_frames':3,'min_tail_frames':4,'max_context_frames':20,'max_phrase_frames':100}]}
    def realization(i,lane,part,bar,pid,phones,nucleus):
        return {'event_id':i,'lane':lane,'part':part,'bar':bar,'profile_id':pid,'review_evidence_sha':digest({'fixture_phoneme_review':i}),'phones':[{'phone':p,'start_frame':a,'end_frame':z,'role':'nucleus' if j==nucleus else 'consonant'} for j,(p,a,z) in enumerate(phones)],'nucleus_index':nucleus,'release_end_frame':phones[-1][2]}
    r={'format':'ueben-experimental-reviewed-phoneme-realization-1','source_sha':source_sha,'canonical_sha':digest(c),'timing_sha':digest(timing),'profiles_sha':digest(profile),'review_method':'explicit-independent-phoneme-timing-review','synthetic_fixture':True,'event_phones':[
        realization('L-S-1-2','L-S','S',1,WHISPER_PROFILE,[('p',55,60),('ɑ',60,68)],1),realization('L-S-1-3','L-S','S',1,WHISPER_PROFILE,[('t',75,80),('u',80,93)],1),
        realization('L-S-2-0','L-S','S',2,WHISPER_PROFILE,[('a',100,125)],0),realization('L-S-2-1','L-S','S',2,WHISPER_PROFILE,[('k',125,130),('ɛ',130,142)],1),realization('L-B-2-0','L-B','B',2,SHOUT_PLACEHOLDER,[('s',105,111),('a',111,118)],1)],'phrases':[
        {'phrase_id':'original-whisper-test','lane':'L-S','part':'S','profile_id':WHISPER_PROFILE,'event_ids':['L-S-1-2','L-S-1-3','L-S-2-0','L-S-2-1'],'start_frame':50,'end_frame':150,'lead_frames':5,'tail_frames':8},
        {'phrase_id':'shout-placeholder-test','lane':'L-B','part':'B','profile_id':SHOUT_PLACEHOLDER,'event_ids':['L-B-2-0'],'start_frame':100,'end_frame':125,'lead_frames':5,'tail_frames':7}]}
    return (source,c,reviews,timing,profile,r)

def relock(bundle,*,sync_receipts=False):
    source,c,reviews,t,p,r=bundle;s=bytes_digest(source);cs=digest(c)
    if sync_receipts:
        for x in reviews:x['events']=deepcopy(c['events']);x['reviewed_canonical_sha']=cs
    t['canonical_sha']=cs;r['canonical_sha']=cs;r['timing_sha']=digest(t);r['profiles_sha']=digest(p)
    return TrustedLocks(s,cs,tuple(digest(x) for x in reviews),digest(t),digest(p),digest(r),p['normal_profile_sha'])

if __name__=='__main__':
    b=fixture();lock=relock(b);s=compile_sidecar(*b,lock);print(json.dumps(s,ensure_ascii=False,indent=2));(ROOT/'synthetic-sidecar.json').write_text(json.dumps(s,ensure_ascii=False,indent=2));(ROOT/'synthetic-fixture.json').write_text(json.dumps({'source':b[0].decode(),'canonical':b[1],'reviews':b[2],'timing':b[3],'profiles':b[4],'realization':b[5],'locks':vars(lock)},ensure_ascii=False,indent=2))
