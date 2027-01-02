"""Experimental model-neutral source-bound unpitched technique sidecar.
No production import, deployment, model loading or score transcription. Caller
must supply trusted, persisted hashes independently of artifacts. For isolated
synthetic fixtures only; real activation deliberately fails closed.
"""
from fractions import Fraction
from dataclasses import dataclass
import hashlib, json, math, re

SR=44100; HOP=512
PARTS=frozenset('S S1 S2 A A1 A2 T T1 T2 B B1 B2'.split())
MIDI=re.compile(r'^[A-G](?:#{1,2}|b{1,2})?[0-8]$')
SHA=re.compile(r'^[0-9a-f]{64}$')
NATIVE_WHISPER_SHA='abbcfa4dc48a5f1986c97a3964894e417db7fd638e8dca6d6b9c73ac982bf7d1'
NATIVE_WHISPER_VOC_SHA='b70f23eb49e5776ddf75971c602cad8c1b4260acde95a5440ed92158ea234ddf'
WHISPER_INVENTORY_SHA='b4817fdf8464ae2e2345e49fb067543c8e223f1072b7719d2faf25fa99a51560'
WHISPER_PROFILE='tiny-tts-original-male-whisper-experimental'
SHOUT_PLACEHOLDER='shout-placeholder-NOT-RENDERABLE'

class ContractError(ValueError): pass

def need(ok,msg):
    if not ok:raise ContractError(msg)

def exact(d,fields,where):
    need(type(d) is dict and set(d)==set(fields.split()),f'{where}: unexpected/missing fields')

def digest(x):return hashlib.sha256(json.dumps(x,ensure_ascii=False,sort_keys=True,separators=(',',':'),allow_nan=False).encode()).hexdigest()
def bytes_digest(b):return hashlib.sha256(b).hexdigest()
def sha(x):return isinstance(x,str) and bool(SHA.fullmatch(x))
def small_id(x):return isinstance(x,str) and 1<=len(x)<=160 and all(31<ord(c)<127 for c in x)
def intf(x):return type(x) is int and 0<=x<=1_000_000_000

def rat(x):
    need(type(x) is list and len(x)==2 and type(x[0]) is int and type(x[1]) is int and x[0]>=0 and 1<=x[1]<=4096 and math.gcd(x[0],x[1])==1,'Noncanonical source rational')
    return Fraction(*x)

def phone(x):
    return isinstance(x,str) and 1<=len(x)<=16 and not any(c.isspace() or c in '<>[]{}' or ord(c)<32 for c in x)

def check_span(a,b,where):need(intf(a) and intf(b) and a<b,f'{where}: invalid frame span')

@dataclass(frozen=True)
class TrustedLocks:
    source_sha:str; canonical_sha:str; reviews:tuple; timing_sha:str; profiles_sha:str; realization_sha:str; normal_profile_sha:str
    def __post_init__(self):
        need(all(sha(x) for x in (self.source_sha,self.canonical_sha,self.timing_sha,self.profiles_sha,self.realization_sha,self.normal_profile_sha)),'Trusted lock digest malformed')
        need(isinstance(self.reviews,tuple) and len(self.reviews)==2 and len(set(self.reviews))==2 and all(sha(x) for x in self.reviews),'Need two distinct independently persisted review receipts')


def canonical(c,locks):
    exact(c,'format source_sha synthetic_fixture rights_verified lanes bars events','canonical')
    need(c['format']=='ueben-experimental-technique-canonical-1' and c['source_sha']==locks.source_sha and digest(c)==locks.canonical_sha,'Canonical lock mismatch')
    need(c['synthetic_fixture'] is True and c['rights_verified'] is True,'Only authorized synthetic fixtures allowed by experimental route')
    need(type(c['lanes']) is list and c['lanes'] and len(c['lanes'])<=12,'Missing/oversized source lanes')
    lanes={}; parts=set()
    for l in c['lanes']:
        exact(l,'lane part source_part source_staff source_voice','lane');name=l['lane']
        need(small_id(name) and name not in lanes and l['part'] in PARTS and l['part'] not in parts,'Duplicate/invalid source lane or part; reviewed split/merge required outside this prototype')
        need(all(small_id(l[k]) for k in ('source_part','source_staff','source_voice')),'Invalid source lane mapping');lanes[name]=l;parts.add(l['part'])
    need(type(c['bars']) is list and c['bars'] and len(c['bars'])<=10000,'Missing/oversized bars')
    bars={};prev=None
    for b in c['bars']:
        exact(b,'bar quarters','bar');n=b['bar'];q=rat(b['quarters']);need(q>0 and q<=64 and intf(n) and (prev is None or n==prev+1),'Invalid source bar order/duration')
        bars[n]=q;prev=n
    ids={};bylane={k:[] for k in lanes};cursor={(l,b):Fraction(0) for l in lanes for b in bars};indices={(l,b):0 for l in lanes for b in bars}
    need(type(c['events']) is list and 0<len(c['events'])<=200000,'Missing/oversized source events')
    for e in c['events']:
        exact(e,'event_id lane part bar index onset_q duration_q kind pitch lyric syllabic tie_start tie_stop technique marking crop_sha','source event')
        key=e['event_id'];lane=e['lane'];bar=e['bar'];need(small_id(key) and key not in ids and lane in lanes and bar in bars and e['part']==lanes[lane]['part'],'Duplicate or foreign source event scope')
        ox=rat(e['onset_q']);q=rat(e['duration_q']);slot=(lane,bar);need(type(e['index']) is int and e['index']==indices[slot] and ox==cursor[slot] and q>0 and ox+q<=bars[bar],'Source event order/coverage/geometry mismatch')
        need(sha(e['crop_sha']),'Missing source crop evidence')
        kind=e['kind'];pitch=e['pitch'];technique=e['technique'];mark=e['marking'];lyric=e['lyric'];need(type(e['tie_start']) is bool and type(e['tie_stop']) is bool and e['syllabic'] in (None,'single','begin','middle','end'),'Invalid reviewed tie/syllabic fields')
        if kind=='note':
            need(isinstance(pitch,str) and bool(MIDI.fullmatch(pitch)) and technique is None and mark is None,'Pitched note cannot be used as unpitched technique; explicit pitched technique belongs elsewhere')
            need((lyric is None or isinstance(lyric,str) and bool(lyric)) and (lyric is not None or e['syllabic'] is None),'Invalid pitched lyric')
        elif kind=='rest':
            need(pitch is None and lyric is None and technique is None and mark is None and e['syllabic'] is None and not e['tie_start'] and not e['tie_stop'],'True rest must contain no pitch/lyric/technique')
        elif kind=='unpitched':
            need(pitch is None and technique in ('speech_whisper','speech_shout') and isinstance(lyric,str) and 0<len(lyric)<=300 and not e['tie_start'] and not e['tie_stop'],'Unpitched event must be explicitly classified and transcribed')
            exact(mark,'marking_sha scope_evidence_sha technique anchor_kind anchor_offset_q policy sustain_end_offset_q release_policy','reviewed technique marking')
            need(all(sha(mark[k]) for k in ('marking_sha','scope_evidence_sha')) and mark['technique']==technique,'Missing exact source marking/scope evidence (dynamics not permitted)')
            need(mark['anchor_kind'] in ('initial_phone','vowel_nucleus') and rat(mark['anchor_offset_q'])<q,'Invalid explicit source anchor')
            need(mark['policy'] in ('attack_only','sustained') and mark['release_policy'] in ('allow_release_before_written_end','sustain_until_written_end'),'Source performance/release policy unspecified')
            need((mark['policy']=='sustained')==(mark['release_policy']=='sustain_until_written_end'),'Inconsistent onset/sustain/release marking')
            if mark['policy']=='sustained':need(rat(mark['anchor_offset_q'])<rat(mark['sustain_end_offset_q'])<=q,'Missing exact reviewed sustained nucleus endpoint')
            else:need(mark['sustain_end_offset_q'] is None,'Attack-only speech cannot silently gain a sustained nucleus')
        else:raise ContractError('Unknown event kind; no pitch-null inference or unreadable fallback')
        ids[key]=e;bylane[lane].append(e);cursor[slot]+=q;indices[slot]+=1
    need(all(cursor[l,b]==bars[b] for l,b in cursor),'Omitted source event, incomplete lane/bar or gap')
    # Global JSON order may interleave lanes, but each lane must be canonical in time.
    for lane,ev in bylane.items():
        need([(e['bar'],e['index']) for e in ev]==sorted((e['bar'],e['index']) for e in ev),'Source lane events reordered across bars')
        prior=None
        for e in ev:
            need(e['tie_stop']==bool(prior and prior['tie_start']) and (not e['tie_stop'] or e['pitch']==prior['pitch'] and e['kind']=='note'),'Broken or unsupported source tie')
            prior=e
        need(not prior['tie_start'],'Dangling source tie')
    return ids,bylane,lanes,bars


def verify_reviews(reviews,c,locks):
    need(type(reviews) is list and len(reviews)==2 and {digest(r) for r in reviews}==set(locks.reviews),'Independent review lock mismatch')
    reviewers=set()
    for r in reviews:
        exact(r,'format source_sha synthetic_fixture reviewer method reviewed_canonical_sha events','review receipt')
        need(r['format']=='ueben-experimental-independent-notation-review-1' and r['source_sha']==locks.source_sha and r['synthetic_fixture'] is True and r['method']=='independent-source-review' and r['reviewed_canonical_sha']==locks.canonical_sha,'Mismatched or unverified source review')
        need(small_id(r['reviewer']) and r['reviewer'] not in reviewers,'Duplicated review identity');reviewers.add(r['reviewer'])
        need(r['events']==c['events'],'Independent review disagreement on event IDs, scope, geometry, explicit marking or lyric')


def timing(t,ids,bylane,bars,locks):
    exact(t,'format source_sha canonical_sha sample_rate hop_size bars grid_points events','performance timing')
    need(t['format']=='ueben-experimental-reviewed-grid-1' and t['source_sha']==locks.source_sha and t['canonical_sha']==locks.canonical_sha and digest(t)==locks.timing_sha,'Timing lock mismatch')
    need(t['sample_rate']==SR and t['hop_size']==HOP,'Wrong rehearsal grid')
    tb={};last=0
    need(type(t['bars']) is list,'Missing timed bars')
    for b in t['bars']:
        exact(b,'bar start_frame end_frame','timed bar');a,z=b['start_frame'],b['end_frame'];check_span(a,z,'timed bar'); need(b['bar'] not in tb and a==last,'Timed bars overlap/gap');tb[b['bar']]=(a,z);last=z
    need(list(tb)==list(bars),'Bar map differs from reviewed source')
    grid={b:{} for b in bars}
    need(type(t['grid_points']) is list,'Missing independently reviewed source quarter/frame grid')
    for g in t['grid_points']:
        exact(g,'bar quarter frame','source time grid');bar=g['bar'];q=rat(g['quarter']);f=g['frame']
        need(bar in grid and q not in grid[bar] and 0<=q<=bars[bar] and intf(f) and tb[bar][0]<=f<=tb[bar][1],'Invalid/duplicate source grid point');grid[bar][q]=f
    for bar,points in grid.items():
        need(points.get(Fraction(0))==tb[bar][0] and points.get(bars[bar])==tb[bar][1],'Incomplete bar source-frame grid')
        fs=[points[q] for q in sorted(points)];need(all(a<b for a,b in zip(fs,fs[1:])),'Nonmonotonic source time map')
    tw={};need(type(t['events']) is list,'Missing timed events')
    for x in t['events']:
        exact(x,'event_id lane part bar onset_q duration_q start_frame end_frame anchor_q anchor_frame sustain_until_q sustain_until_frame','timed event');ident=x['event_id']; need(ident in ids and ident not in tw,'Foreign/duplicate timed event');e=ids[ident]
        need(all(x[k]==e[k] for k in ('lane','part','bar','onset_q','duration_q')),'Timed source scope/beat geometry differs');a,z=x['start_frame'],x['end_frame'];check_span(a,z,'timed event');ba,bz=tb[x['bar']];need(ba<=a<z<=bz,'Event outside source bar');points=grid[x['bar']];on=rat(e['onset_q']);off=on+rat(e['duration_q']);need(points.get(on)==a and points.get(off)==z,'Event time differs from independently reviewed source grid')
        if e['kind']=='unpitched':
            q=rat(x['anchor_q']);need(q==rat(e['onset_q'])+rat(e['marking']['anchor_offset_q']) and intf(x['anchor_frame']) and a<=x['anchor_frame']<z and points.get(q)==x['anchor_frame'],'Timed attack moved from reviewed source anchor')
            if rat(e['marking']['anchor_offset_q'])==0:need(x['anchor_frame']==a,'Onset anchor is not the source onset')
            if e['marking']['policy']=='sustained':
                sq=rat(x['sustain_until_q']);need(sq==on+rat(e['marking']['sustain_end_offset_q']) and intf(x['sustain_until_frame']) and x['anchor_frame']<x['sustain_until_frame']<=z and points.get(sq)==x['sustain_until_frame'],'Sustained nucleus endpoint moved off reviewed source grid')
            else:need(x['sustain_until_q'] is None and x['sustain_until_frame'] is None,'Attack-only event has an unreviewed sustain endpoint')
        else:need(all(x[k] is None for k in ('anchor_q','anchor_frame','sustain_until_q','sustain_until_frame')),'Pitched or rest event has a speech anchor')
        tw[ident]=x
    need(set(tw)==set(ids),'Timed ledger omitted source events')
    for lane,events in bylane.items():
        end=0
        for e in events:
            x=tw[e['event_id']];need(x['start_frame']==end,'Timed lane gap/overlap: all rests must be explicit');end=x['end_frame']
        need(end==last,'Incomplete timed lane')
    return tw,last


def profiles(p,locks):
    exact(p,'format normal_profile_sha synthetic_fixture profiles','profile registry')
    need(p['format']=='ueben-experimental-technique-profiles-1' and p['synthetic_fixture'] is True and p['normal_profile_sha']==locks.normal_profile_sha and digest(p)==locks.profiles_sha,'Profile registry lock mismatch or moved ordinary native profile')
    found={}
    for x in p['profiles']:
        exact(x,'profile_id technique backend status experimental_render publication inventory_sha inventory model_sha vocoder_sha min_phone_frames min_lead_frames min_tail_frames max_context_frames max_phrase_frames','technique profile')
        k=x['profile_id'];need(k not in found and k in (WHISPER_PROFILE,SHOUT_PLACEHOLDER),'Unknown or duplicate technique profile')
        need(x['publication'] is False,'Experimental technique cannot publish')
        inv=x['inventory'];need(type(inv) is list and all(phone(v) for v in inv) and len(inv)==len(set(inv)) and digest(inv)==x['inventory_sha'],'Locked exact phoneme inventory mismatch')
        need(all(intf(x[h]) for h in ('min_phone_frames','min_lead_frames','min_tail_frames','max_context_frames','max_phrase_frames')) and 1<=x['min_phone_frames']<=32 and x['max_context_frames']>=max(x['min_lead_frames'],x['min_tail_frames']) and 1<=x['max_phrase_frames']<=3000,'Unsafe experimental context limits')
        if k==WHISPER_PROFILE:
            need(x['technique']=='speech_whisper' and x['backend']=='tiny-tts' and x['status']=='listening-approved-experimental' and x['experimental_render'] is True and x['model_sha']==NATIVE_WHISPER_SHA and x['vocoder_sha']==NATIVE_WHISPER_VOC_SHA and x['inventory_sha']==WHISPER_INVENTORY_SHA and inv,'Whisper profile pin or approval scope invalid')
        else:
            need(x['technique']=='speech_shout' and x['backend']=='placeholder' and x['status']=='placeholder-blocked' and x['experimental_render'] is False and x['model_sha'] is None and x['vocoder_sha'] is None,'Placeholder shout may never render')
        found[k]=x
    need(set(found)=={WHISPER_PROFILE,SHOUT_PLACEHOLDER},'Technique registry incomplete')
    return found


def realize(r,ids,tw,bylane,registry,locks):
    exact(r,'format source_sha canonical_sha timing_sha profiles_sha review_method synthetic_fixture event_phones phrases','realization plan')
    need(r['format']=='ueben-experimental-reviewed-phoneme-realization-1' and r['review_method']=='explicit-independent-phoneme-timing-review' and r['synthetic_fixture'] is True and r['source_sha']==locks.source_sha and r['canonical_sha']==locks.canonical_sha and r['timing_sha']==locks.timing_sha and r['profiles_sha']==locks.profiles_sha and digest(r)==locks.realization_sha,'Unreviewed realization or wrong persisted locks')
    required={i:e for i,e in ids.items() if e['kind']=='unpitched'};ep={}
    need(type(r['event_phones']) is list and type(r['phrases']) is list,'Missing reviewed phoneme realization')
    for x in r['event_phones']:
        exact(x,'event_id lane part bar profile_id review_evidence_sha phones nucleus_index release_end_frame','phone realization');i=x['event_id'];need(i in required and i not in ep,'Duplicate/foreign/unpitched coverage mismatch');e=required[i];t=tw[i]
        need(all(x[k]==e[k] for k in ('lane','part','bar')) and sha(x['review_evidence_sha']),'Foreign pronunciation scope or missing evidence')
        profile=registry.get(x['profile_id']);need(profile and profile['technique']==e['technique'],'Wrong technique profile')
        phones=x['phones'];need(type(phones) is list and 1<=len(phones)<=50,'Missing explicit reviewed phoneme tokens')
        ni=x['nucleus_index'];need(type(ni) is int and 0<=ni<len(phones),'Missing explicit reviewed nucleus')
        prior=None
        for ph in phones:
            exact(ph,'phone start_frame end_frame role','phoneme interval');a,z=ph['start_frame'],ph['end_frame'];check_span(a,z,'phoneme interval')
            need(phone(ph['phone']) and ph['phone'] in profile['inventory'],'Unsupported exact phone; no text fallback/substitution')
            need(t['start_frame']<=a<z<=t['end_frame'] and (prior is None or prior==a),'Phone interval outside reviewed source or noncontiguous')
            need(z-a>=profile['min_phone_frames'] and ph['role'] in ('consonant','nucleus','modifier'),'Unsupported short or unknown phoneme role')
            prior=z
        need([j for j,s in enumerate(phones) if s['role']=='nucleus']==[ni],'Nucleus role/index disagreement')
        anchor=phones[0]['start_frame'] if e['marking']['anchor_kind']=='initial_phone' else phones[ni]['start_frame'];need(anchor==t['anchor_frame'],'Reviewed attack/vowel anchor mismatch')
        need(type(x['release_end_frame']) is int and x['release_end_frame']==phones[-1]['end_frame'],'Unverified release endpoint')
        if e['marking']['policy']=='sustained':need(x['release_end_frame']==t['end_frame'] and phones[ni]['end_frame']==t['sustain_until_frame'],'Sustained source cannot become early-ending attack-only speech or shorten its reviewed nucleus')
        ep[i]=x
    need(set(ep)==set(required),'Unpitched realization lost source events')
    phrases=[];seen=set();byid={};
    for x in r['phrases']:
        exact(x,'phrase_id lane part profile_id event_ids start_frame end_frame lead_frames tail_frames','phrase');key=x['phrase_id'];need(small_id(key) and key not in byid,'Duplicate or invalid phrase ID');byid[key]=True
        li=x['event_ids'];need(type(li) is list and li and len(li)==len(set(li)) and not any(i in seen for i in li) and all(i in ep for i in li),'Phrase merged/duplicated/dropped unknown source events')
        first=tw[li[0]];last=tw[li[-1]];a,z=x['start_frame'],x['end_frame'];check_span(a,z,'phrase')
        need(x['lane']==first['lane'] and x['part']==first['part'] and a==first['start_frame'] and z==last['end_frame'],'Phrase crosses exact source interval or lane')
        profile=registry.get(x['profile_id']);need(profile is not None and all(ep[i]['profile_id']==x['profile_id'] and tw[i]['lane']==x['lane'] and tw[i]['part']==x['part'] for i in li),'Mixed technique or part in phrase')
        # Source sequence must be uninterrupted; no pitched or rest borrowing.
        ledger=[e['event_id'] for e in bylane[x['lane']]];j=ledger.index(li[0]);need(ledger[j:j+len(li)]==li,'Phrase crosses explicit rest or pitched event, or reorders source IDs')
        need(z-a<=profile['max_phrase_frames'],'Phrase exceeds bounded renderer context')
        lead=ep[li[0]]['phones'][0]['start_frame']-a;tail=z-ep[li[-1]]['release_end_frame']
        need(type(x['lead_frames']) is int and type(x['tail_frames']) is int and (lead,tail)==(x['lead_frames'],x['tail_frames']) and profile['min_lead_frames']<=lead<=profile['max_context_frames'] and profile['min_tail_frames']<=tail<=profile['max_context_frames'],'Native context cannot fit within reviewed source phrase; never cut or leak into rest')
        seen.update(li)
        status='isolated_experimental_render_candidate' if profile['experimental_render'] else 'held_placeholder_no_renderer';phrases.append({**x,'technique':profile['technique'],'status':status,'publication_allowed':False,'events':[ep[i] for i in li]})
    need(seen==set(ep),'Phrase list did not account for every unpitched event')
    for lane in bylane:
        spans=sorted((p['start_frame'],p['end_frame']) for p in phrases if p['lane']==lane);need(all(a[1]<=b[0] for a,b in zip(spans,spans[1:])),'Phrase overlap within part')
    return phrases


def compile_sidecar(source_bytes,c,reviews,t,p,r,locks):
    need(type(source_bytes) is bytes and bytes_digest(source_bytes)==locks.source_sha,'Wrong authorised source bytes')
    ids,bylane,lanes,bars=canonical(c,locks);verify_reviews(reviews,c,locks);tw,total=timing(t,ids,bylane,bars,locks);registry=profiles(p,locks);phrases=realize(r,ids,tw,bylane,registry,locks)
    ordinary=[i for i,e in ids.items() if e['kind']=='note'];rests=[{'event_id':i,'lane':e['lane'],'part':e['part'],'bar':e['bar'],'start_frame':tw[i]['start_frame'],'end_frame':tw[i]['end_frame']} for i,e in ids.items() if e['kind']=='rest']
    # Explicit, lossless partition; no old native rendering fallback for unpitched.
    all_unpitched=[i for x in phrases for i in x['event_ids']];need(len(ordinary)+len(rests)+len(all_unpitched)==len(ids) and set(ordinary+[x['event_id'] for x in rests]+all_unpitched)==set(ids),'Partition dropped/duplicated source events')
    return {'format':'ueben-experimental-unpitched-sidecar-1','source_sha':locks.source_sha,'canonical_sha':locks.canonical_sha,'timing_sha':locks.timing_sha,'profiles_sha':locks.profiles_sha,'realization_sha':locks.realization_sha,'review_shas':list(locks.reviews),'normal_profile_sha':locks.normal_profile_sha,'sample_rate':SR,'hop_size':HOP,'frames_total':total,'normal_note_event_ids':ordinary,'true_rests':rests,'phrases':phrases,'full_event_ledger':list(ids.values()),'publication_allowed':False,'requires_new_verified_technique_path':True,'holds':[x['phrase_id'] for x in phrases if x['status']=='held_placeholder_no_renderer']}


def require_isolated_render(sidecar,phrase_id,profiles_registry,locks,expected_sidecar_sha):
    need(sha(expected_sidecar_sha) and digest(sidecar)==expected_sidecar_sha and sidecar['source_sha']==locks.source_sha and sidecar['canonical_sha']==locks.canonical_sha and sidecar['timing_sha']==locks.timing_sha and sidecar['realization_sha']==locks.realization_sha and sidecar['normal_profile_sha']==locks.normal_profile_sha and sidecar['format']=='ueben-experimental-unpitched-sidecar-1' and sidecar['publication_allowed'] is False and sidecar['profiles_sha']==locks.profiles_sha and digest(profiles_registry)==locks.profiles_sha,'Render guard: wrong sidecar/profile or publication scope')
    matches=[p for p in sidecar['phrases'] if p['phrase_id']==phrase_id];need(len(matches)==1,'Unknown phrase')
    phrase=matches[0];need(phrase['profile_id']==WHISPER_PROFILE and phrase['technique']=='speech_whisper' and phrase['status']=='isolated_experimental_render_candidate' and phrase['publication_allowed'] is False,'Placeholder shout or unauthorized profile blocked from render')
    return {'experimental_only':True,'phrase':phrase,'profile_sha':locks.profiles_sha,'source_sha':locks.source_sha,'publication_allowed':False}
