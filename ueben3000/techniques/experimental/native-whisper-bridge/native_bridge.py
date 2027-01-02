"""Conservative synthetic source→typed XML→sidecar→native whisper→technical PCM proof.
No external source score, production activation or actual shout rendering.
The ordinary pitched stem is explicitly an isolated technical A3 sine test only.
"""
from pathlib import Path
from fractions import Fraction
import sys,json,hashlib,copy
import numpy as np
import onnxruntime as rt
from scipy.signal import resample_poly
from scipy.io.wavfile import read,write
ROOT=Path(__file__).parent
for dep in (ROOT/'source_dependencies', ROOT.parent/'unpitched-sidecar'):
    if dep.exists():sys.path.insert(0,str(dep))
import musicxml_technique_adapter as mx
import technique_contract as contract
NATIVE=ROOT/'native_dependency' if (ROOT/'native_dependency'/'model').exists() else ROOT.parent
sys.path.insert(0,str(NATIVE))
import direct_audition as tiny
import duration_probe as probe_graph
SR=44100;HOP=512; RATIO=Fraction(HOP*tiny.SR,SR*tiny.HOP)
VOWELS=set('aeiouɑɛɔɪ')

def check(ok,msg):
    if not ok:raise ValueError(msg)

def load_locked():
    raw=(ROOT/'original-technical-speech-fixture.musicxml').read_bytes();receipt=json.loads((ROOT/'source-receipts.json').read_text());lock=json.loads((ROOT/'trusted-fixture-locks.json').read_text());saved=json.loads((ROOT/'mixed-technique-sidecar.json').read_text());reviews=receipt['reviews'];al=mx.AdapterLocks(lock['source_sha'],tuple(lock['adapter_review_shas']),lock['expected_canonical_sha'])
    packet=mx.verify_and_adapt(raw,reviews,al);check(packet['status']=='verified_synthetic_only','Source adapter held');c=packet['canonical'];check(packet['canonical_sha']==lock['expected_canonical_sha'],'Source canonical hash drift')
    check(packet==receipt['adapter'],'Persisted typed source receipt differs from actual bytes')
    rlock=lock['sidecar_locks'];sl=contract.TrustedLocks(rlock['source_sha'],rlock['canonical_sha'],tuple(rlock['reviews']),rlock['timing_sha'],rlock['profiles_sha'],rlock['realization_sha'],rlock['normal_profile_sha'])
    sr=[{'format':'ueben-experimental-independent-notation-review-1','source_sha':packet['source_sha'],'synthetic_fixture':True,'reviewer':r['reviewer'],'method':'independent-source-review','reviewed_canonical_sha':packet['canonical_sha'],'events':copy.deepcopy(r['source_events'])} for r in reviews]
    sidecar=contract.compile_sidecar(raw,c,sr,receipt['timing'],receipt['profile'],receipt['realization'],sl);check(sidecar==saved and contract.digest(sidecar)==lock['sidecar_sha'],'Persisted sidecar differs from re-verification');check(sidecar['publication_allowed'] is False,'No publication possible')
    return sidecar,sl,lock['sidecar_sha'],receipt['profile'],receipt['timing']

def session(p):
    opts=rt.SessionOptions();opts.intra_op_num_threads=1;opts.inter_op_num_threads=1
    return rt.InferenceSession(str(p),sess_options=opts,providers=['CPUExecutionProvider'])

def sha_file(path):return hashlib.sha256(path.read_bytes()).hexdigest()
def dbrms(w):return float(20*np.log10(max(np.sqrt(np.mean(w.astype(float)**2)),1e-10))) if len(w) else None

def native_feed(phrase):
    """Use exactly reviewed explicit direct tokens. Spaces are model context,
    never true source rests. Source SHA and reviewed profile checked earlier."""
    tokens=['<burst>','<hushed_whisper>'];slices=[]
    for event in phrase['events']:
        start=len(tokens);phones=event['phones'];check(phones and all(x['phone'] in tiny.SID for x in phones),'Unsupported direct model symbol')
        tokens.extend(x['phone'] for x in phones);end=len(tokens);slices.append((start,end,event));tokens.append(' ')
    ids=[tiny.SID[x] for x in tokens];cfg=tiny.STYLE['prompts']['malay_male']['whisper'];vec=np.asarray(cfg['style'],np.float32);vec[-1]=vec[-1] or tiny.STYLE['human']['malay_male'];noise=np.random.default_rng(42).standard_normal((1,len(ids),3)).astype(np.float32)
    feed={'phonemes':np.array([ids],np.int64),'speaker':np.array([tiny.META['speakers'].index('malay_male')],np.int64),'language':np.array([tiny.META['langs'].index('de')],np.int64),'style':vec[None],'noise':noise,'guide':np.array([cfg['guide']],np.float32)}
    return tokens,slices,feed

def allocation(phrase,tokens,slices,natural,timed):
    """Turn explicit reviewed source phone intervals into discrete model frames.
    No inferred timing and no waveform stretching. Reject any plan that cannot
    preserve real native consonant length or fit bounded vowel/context."""
    start,end=phrase['start_frame'],phrase['end_frame'];n=np.asarray(natural,dtype=int);check(len(n)==len(tokens) and np.all(n>=1),'Native duration vector invalid');out=n.copy();bound=[];total_mel=int((end-start)*RATIO)+1
    first=slices[0][2]['phones'][0]['start_frame'];lead=round((first-start)*RATIO);check(lead==int(n[:slices[0][0]].sum()),'Native opening does not fit explicitly reviewed source context')
    for j,(lo,hi,event) in enumerate(slices):
        phones=event['phones'];tm=timed[event['event_id']];
        check(phones[0]['start_frame']==tm['anchor_frame'],'This accepted prototype supports only reviewed initial-phone attacks, not unimplemented alternative anchor')
        records=[]
        for k,ph in enumerate(phones):
            a,z=round((ph['start_frame']-start)*RATIO),round((ph['end_frame']-start)*RATIO);requested=z-a;idx=lo+k;orig=int(n[idx])
            check(requested>=1,'Source interval collapses on model grid')
            if ph['role']=='consonant':check(requested==orig,'Consonant duration would change; hold instead of stretching')
            elif ph['role']=='nucleus':check(ph['phone'] in VOWELS and max(2,int(np.ceil(.60*orig)))<=requested<=int(np.floor(1.60*orig)),'Sustained/vowel duration cannot fit native bounded allocation; no stretching')
            else:raise ValueError('Unsupported modifier realization: hold')
            out[idx]=requested;records.append({'phone':ph['phone'],'role':ph['role'],'source_frame_interval':[ph['start_frame'],ph['end_frame']],'native_frame_interval':[a,z],'natural_duration_frames':orig,'applied_duration_frames':requested,'start_rounding_error_ms':(a*tiny.HOP/tiny.SR-(ph['start_frame']-start)*HOP/SR)*1000,'end_rounding_error_ms':(z*tiny.HOP/tiny.SR-(ph['end_frame']-start)*HOP/SR)*1000})
        last=round((phones[-1]['end_frame']-start)*RATIO);nxt=round((slices[j+1][2]['phones'][0]['start_frame']-start)*RATIO) if j+1<len(slices) else total_mel;gap=nxt-last;orig_gap=int(n[hi]);check(tokens[hi]==' ' and max(1,int(np.ceil(.50*orig_gap)))<=gap<=int(np.floor(1.60*orig_gap)),'Native separator/release context outside bounded allocation');out[hi]=gap
        bound.append({'event_id':event['event_id'],'reviewed_attack_frame':tm['anchor_frame'],'reviewed_release_frame':event['release_end_frame'],'phones':records})
    check(out.sum()==total_mel,'Source/model total-frame mismatch');cumulative=np.cumsum(np.r_[0,out]);
    for (lo,hi,event),b in zip(slices,bound):
        for k,record in enumerate(b['phones']):check([int(cumulative[lo+k]),int(cumulative[lo+k+1])]==record['native_frame_interval'],'Token boundary does not match reviewed source phoneme interval')
    return out.astype(np.float32)[None],bound

def render_whisper(sidecar,sl,expected_sha,profiles,timing):
    check(sha_file(NATIVE/'model/am.int8.onnx')==contract.NATIVE_WHISPER_SHA and sha_file(NATIVE/'model/voc.int8.onnx')==contract.NATIVE_WHISPER_VOC_SHA,'Native model graph pin mismatch')
    hashes=probe_graph.create_graphs();base=session(NATIVE/'model/am.int8.onnx');probe=session(NATIVE/'derived-duration-probe.onnx');override=session(NATIVE/'derived-duration-override.onnx');voc=session(NATIVE/'model/voc.int8.onnx');stem=np.zeros(sidecar['frames_total']*HOP,np.float32);written=np.zeros(stem.size,bool);report=[];timed={x['event_id']:x for x in timing['events']}
    for p in sidecar['phrases']:
        if p['status']=='held_placeholder_no_renderer':
            try:contract.require_isolated_render(sidecar,p['phrase_id'],profiles,sl,expected_sha)
            except contract.ContractError:pass
            else:raise ValueError('Placeholder dispatched for rendering')
            continue
        rq=contract.require_isolated_render(sidecar,p['phrase_id'],profiles,sl,expected_sha);check(rq['experimental_only'] is True and p['part']=='S','Unexpected technique test lane')
        tokens,slices,feed=native_feed(p);original=base.run(None,feed);natural=probe.run(None,feed);identity=override.run(None,{**feed,probe_graph.OVERRIDE:natural[2]});check(all(np.array_equal(a,b) for a,b in zip(original,natural[:2])) and all(np.array_equal(a,b) for a,b in zip(natural[:2],identity[:2])),'Original/identity graph changed')
        duration,bounds=allocation(p,tokens,slices,natural[2][0],timed);mel,f0,pred,fids=override.run(None,{**feed,probe_graph.OVERRIDE:duration});counts=np.bincount(fids[0],minlength=len(tokens));check(np.array_equal(counts,duration[0].astype(int)) and np.array_equal(pred,natural[2]) and np.all(f0<=1),'Actual frame map or native whisper changed')
        source=tiny.source_stft(f0[0]);r,i=voc.run(None,{'mel':mel,'f0':f0,'src_re':source.real.copy(),'src_im':source.imag.copy()});raw=tiny.inverse(r+1j*i);check(len(raw)==(int(counts.sum())-1)*tiny.HOP and np.isfinite(raw).all(),'Native PCM length/nonfinite mismatch')
        audio=tiny.balance(raw,'whisper');wp=tiny.periodic(audio);check(wp is not None and wp<=.10,'Actual waveform not acceptably unvoiced')
        pcm=resample_poly(audio,147,80).astype(np.float32);a=p['start_frame']*HOP;z=p['end_frame']*HOP;pad=z-a-len(pcm);lead=dbrms(pcm[:round(.015*SR)]);tail=dbrms(pcm[-round(.025*SR):]);check(0<=pad<round(tiny.HOP*SR/tiny.SR)+1 and lead<-55 and tail<-55,'Native context cannot fit source envelope without truncation')
        check(not np.any(written[a:z]),'Native technique phrase collision');written[a:z]=True;stem[a:a+len(pcm)]=pcm
        for b in bounds:
            tm=timed[b['event_id']];x=stem[tm['start_frame']*HOP:tm['end_frame']*HOP];b['actual_interval_rms_dbfs']=dbrms(x);check(b['actual_interval_rms_dbfs']>-55,'Source speech event has no audible energy')
        report.append({'phrase_id':p['phrase_id'],'source_event_ids':p['event_ids'],'source_frames':[p['start_frame'],p['end_frame']],'tokens':tokens,'natural_durations':natural[2][0].astype(int).tolist(),'applied_durations':duration[0].astype(int).tolist(),'actual_frame_token_counts':counts.tolist(),'native_f0_voiced_fraction':float(np.mean(f0>1)),'waveform_periodic_fraction':wp,'pcm_samples':len(pcm),'tail_pad_samples':pad,'leading_rms_dbfs':lead,'tail_rms_dbfs':tail,'reviewed_phone_bounds':bounds,'native_identity_max_delta':0.0})
    rest=[]
    for x in sidecar['true_rests']:
        if x['part']=='S':
            w=stem[x['start_frame']*HOP:x['end_frame']*HOP];check(not np.any(w),'Technique true rest contains PCM');rest.append({'event_id':x['event_id'],'source_frames':[x['start_frame'],x['end_frame']],'samples':len(w),'max_abs':0.0})
    return stem,report,rest,hashes

def tone_placeholder(sidecar,timing):
    """A3 220Hz sine signal, explicitly not a sung voice, musical score, or native DiffSinger."""
    t={x['event_id']:x for x in timing['events']};ledger={x['event_id']:x for x in sidecar['full_event_ledger']};stem=np.zeros(sidecar['frames_total']*HOP,np.float32);written=np.zeros(stem.size,bool);evidence=[]
    for id_ in sidecar['normal_note_event_ids']:
        e=ledger[id_];check(e['part']=='B' and e['pitch']=='A3' and e['kind']=='note','Technical fixture only: refusing nonplaceholder pitched note')
        x=t[id_];a=x['start_frame']*HOP;z=x['end_frame']*HOP;check(not np.any(written[a:z]),'Pitched placeholder overlap');written[a:z]=True;length=z-a;w=.035*np.sin(2*np.pi*220*np.arange(length)/SR);fade=min(round(.008*SR),length//2);w[:fade]*=np.linspace(0,1,fade);w[-fade:]*=np.linspace(1,0,fade);stem[a:z]=w.astype(np.float32);evidence.append({'event_id':id_,'part':'B','pitch':'A3','frequency_hz':220,'source_frames':[x['start_frame'],x['end_frame']],'samples':length,'rms_dbfs':dbrms(w),'role':'isolated technical test tone NOT DiffSinger'})
    rest=[]
    for x in sidecar['true_rests']:
        if x['part']=='B':
            a=x['start_frame']*HOP;z=x['end_frame']*HOP;check(not np.any(stem[a:z]),'Technical pitch rest contains PCM');rest.append({'event_id':x['event_id'],'samples':z-a,'max_abs':0})
    return stem,evidence,rest

def pcm16(a):check(np.isfinite(a).all() and max(abs(a))<1,'Clipping/nonfinite audio');return np.rint(a*32767).astype(np.int16)
def save_and_decode(name,x):
    path=ROOT/name;write(path,SR,x);rate,y=read(path);check(rate==SR and y.dtype==np.int16 and np.array_equal(x,y),'Decoded PCM differs from validated output');return y,{'filename':name,'sha256':sha_file(path),'samples':len(y),'peak':float(np.max(abs(y.astype(np.int32)))/32768),'rms_dbfs':dbrms(y.astype(float)/32768)}

def main():
    sidecar,sl,expected,profiles,timing=load_locked();s,phrases,srests,hashes=render_whisper(sidecar,sl,expected,profiles,timing);b,tones,brests=tone_placeholder(sidecar,timing);si,sm=save_and_decode('technical-whisper-S.wav',pcm16(s));bi,bm=save_and_decode('technical-placeholder-tone-B.wav',pcm16(b));mix=si.astype(np.int32)+bi.astype(np.int32);check(max(abs(mix))<=32767,'Mix would clip; no automatic change to voice');mi,mm=save_and_decode('Ueben3000-Original-Synthetic-Typed-Timing-Proof.wav',mix.astype(np.int16));check(np.array_equal(mi.astype(np.int32),si.astype(np.int32)+bi.astype(np.int32)),'Mix altered stems');check(len(mi)==sidecar['frames_total']*HOP,'Incorrect decoded output timeline')
    # Explicit same-clock true rest in both rendered lanes; held A has no audio
    # artifact and cannot be treated as successfully rendered silence.
    a,z=84*HOP,105*HOP;check(not np.any(si[a:z]) and not np.any(bi[a:z]) and not np.any(mi[a:z]),'Decoded shared source rest not exact digital zero');check(sidecar['holds']==['shout-held'],'Missing shout placeholder hold');check(not (ROOT/'technical-shout-A.wav').exists(),'Unexpected shout audio artifact')
    phone_flags=[]
    for ph in phrases:
        for bnd in ph['reviewed_phone_bounds']:
            for phone in bnd['phones']:
                x,z=phone['source_frame_interval'];data=si[x*HOP:z*HOP].astype(float)/32768;phone['decoded_source_window_rms_dbfs']=dbrms(data)
                if phone['decoded_source_window_rms_dbfs']<-52:
                    phone_flags.append({'event_id':bnd['event_id'],'phone':phone['phone'],'reason':'Low decoded energy inside reviewed phone window; natural whisper may be quiet, independent pronunciation/attack review required','rms_dbfs':phone['decoded_source_window_rms_dbfs']})
    report={'source_sha':sidecar['source_sha'],'canonical_sha':sidecar['canonical_sha'],'sidecar_sha':expected,'normal_profile_sha':sidecar['normal_profile_sha'],'ordinary_pitched_placeholder_only':True,'native_model_hashes':hashes,'publication_allowed':False,'held_source_events':[{'event_id':'A-0','reason':'shout placeholder no renderer','audio_artifact':None}], 'whisper_phrases':phrases,'whisper_true_rests':srests,'tone_events':tones,'tone_true_rests':brests,'actual_decoded_stems':[sm,bm],'actual_decoded_mix':mm,'shared_decoded_true_rest':{'source_frames':[84,105],'samples':z-a,'max_abs':0},'sample_rate':SR,'hop_size':HOP,'expected_samples':sidecar['frames_total']*HOP,'actual_samples':len(mi),'decoded_mix_exact_integer_sum':True,'acoustic_phone_review_flags':phone_flags,'acoustic_attack_validation':'Actual PCM energy per source event and unvoiced/rest/quiet boundaries verified. Native token frame map is not independent verification of audible consonant onset or pronunciation. No publication or real score.'};(ROOT/'native-bridge-report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False));print(json.dumps(report,indent=2,ensure_ascii=False))
if __name__=='__main__':main()
