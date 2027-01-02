"""Pinned native-length-regulator proof on original nonce speech; no score.
Exact reviewed source intervals are on 44.1k/512 grid. Only duration tensor is
changed upstream of acoustic generation, never a post-render time stretch.
"""
from pathlib import Path
from fractions import Fraction
import hashlib,json
import numpy as np
import onnxruntime as rt
from scipy.signal import resample_poly
from scipy.io.wavfile import write
from direct_audition import SID,META,STYLE,source_stft,inverse,balance,periodic,SR,HOP,VH
from direct_phonemes import PhoneEvent, encode_event
from duration_probe import create_graphs,OVERRIDE
ROOT=Path(__file__).parent
REHEARSAL_SR=44100;REHEARSAL_HOP=512
# No musical reference: original nonce syllables on explicit arbitrary time intervals.
FIXTURE=[('pɑ',3,10),('tu',16,24),('kɛ',29,37),('mɔ',43,51),('nɪ',56,66),('ʃa',72,83)]
TOTAL=110
SOURCE=hashlib.sha256(json.dumps(FIXTURE,ensure_ascii=False,separators=(',',':')).encode()).hexdigest()
LOCK=hashlib.sha256(json.dumps(SID,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest()
VOWELS=set('aeiouɑɛɔɪ')
RATIO=Fraction(REHEARSAL_HOP*SR,REHEARSAL_SR*HOP)

def onnx_session(p):
    opt=rt.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
    return rt.InferenceSession(str(p),opt,providers=['CPUExecutionProvider'])

def input_fixture():
    tokens=['<burst>','<hushed_whisper>']; groups=[]
    for i,(sy,a,b) in enumerate(FIXTURE):
        event=PhoneEvent(SOURCE,str(i),a,b,'speech_whisper',tuple(sy));encoded=encode_event(event,SID,inventory_sha256=LOCK)
        q=len(tokens);tokens.extend(sy);z=len(tokens);groups.append((q,z,a,b));tokens.append(' ')
    ids=[SID[t] for t in tokens];prompt=STYLE['prompts']['malay_male']['whisper'];v=np.asarray(prompt['style'],np.float32);v[-1]=v[-1] or STYLE['human']['malay_male'];noise=np.random.default_rng(42).standard_normal((1,len(ids),3)).astype(np.float32)
    feed={'phonemes':np.array([ids],np.int64),'speaker':np.array([META['speakers'].index('malay_male')],np.int64),'language':np.array([META['langs'].index('de')],np.int64),'style':v[None],'noise':noise,'guide':np.array([prompt['guide']],np.float32)}
    return tokens,groups,feed

def native_frames(values,expected):
    """Reject non-integral, nonfinite, zero or mismatched native durations."""
    a=np.asarray(values)
    if a.ndim!=1 or len(a)!=expected or a.dtype.kind not in 'iuf' or not np.isfinite(a).all() or np.any(a<1) or np.any(a!=np.floor(a)) or np.any(a>4096):
        raise ValueError('Invalid native token lengths')
    return a.astype(np.int64)

def allocate_bounded(original,phones,target):
    """Keep every consonant's predicted frames, allocate residual only to vowels.
    No dropped/truncated phoneme or over-compressed vowel; refuse infeasible.
    """
    if type(target) not in (int,np.int64,np.int32) or not 1<=target<=4096:raise ValueError('Invalid requested duration')
    original=native_frames(original,len(phones)); out=original.copy(); v=[i for i,p in enumerate(phones) if p in VOWELS]
    if len(v)!=1:raise ValueError('Prototype requires exactly one explicit vowel nucleus per event')
    k=v[0];value=target-int(original.sum()-original[k]);low=max(2,int(np.ceil(.60*original[k])));high=max(low,int(np.floor(1.60*original[k])))
    if not low<=value<=high:raise ValueError(f'Cannot preserve consonants and bounded vowel for {phones}: {value} not {low}..{high}')
    out[k]=value
    return out

def choose_duration(tokens,groups,native):
    native=native_frames(native,len(tokens));target=native.copy();boundaries=[]
    # Each source boundary rounds to the nearest model acoustic frame. One
    # terminal frame is an iSTFT endpoint, not an audio frame. Floor output
    # duration to fit source total and pad only extra tail < one model hop.
    total_audio=int(TOTAL*RATIO);total_mel=total_audio+1
    first=round(groups[0][2]*RATIO);lead=int(native[:groups[0][0]].sum())
    if first!=lead:raise ValueError('Lead context differs; cannot move whisper control token')
    for i,(lo,hi,a,b) in enumerate(groups):
        if a>=b or (i>0 and a<groups[i-1][3]):raise ValueError('Overlapping source interval')
        st=round(a*RATIO);end=round(b*RATIO);nxt=round(groups[i+1][2]*RATIO) if i+1<len(groups) else total_mel
        alloc=allocate_bounded(native[lo:hi],tokens[lo:hi],end-st);target[lo:hi]=alloc
        gap=nxt-end; native_gap=int(native[hi]);
        if not max(1,int(np.ceil(.50*native_gap)))<=gap<=int(np.floor(1.60*native_gap)):
            raise ValueError(f'Rest outside native bounded timing: {gap} vs {native_gap}')
        if tokens[hi]!=' ':raise ValueError('Source rest not bound to separator token')
        target[hi]=gap
        boundaries.append(dict(source_start=a,source_end=b,start_native=st,end_native=end,token_start=lo,token_end=hi,rest_native=gap,phones=tokens[lo:hi],durations=alloc.tolist()))
    if target.sum()!=total_mel:raise ValueError('Total native duration mismatch')
    actual=np.cumsum(np.r_[0,target]);
    for b in boundaries:
        if actual[b['token_start']]!=b['start_native'] or actual[b['token_end']]!=b['end_native']:raise ValueError('Internal source boundary mismatch')
    return target.astype(np.float32)[None],boundaries

def vocode(voc,mel,f0):
    source=source_stft(f0[0]);r,i=voc.run(None,{'mel':mel,'f0':f0,'src_re':source.real.copy(),'src_im':source.imag.copy()});return inverse(r+1j*i)

def db(w):return float(20*np.log10(max(np.sqrt(np.mean(w*w)),1e-10))) if len(w) else None

def main():
    digests=create_graphs();tokens,groups,feed=input_fixture();native_graph=onnx_session(ROOT/'model/am.int8.onnx');probe=onnx_session(ROOT/'derived-duration-probe.onnx');override=onnx_session(ROOT/'derived-duration-override.onnx');voc=onnx_session(ROOT/'model/voc.int8.onnx')
    base=native_graph.run(None,feed);p=probe.run(None,feed);ident=override.run(None,{**feed,OVERRIDE:p[2]});
    if not all(np.array_equal(a,b) for a,b in zip(base,p[:2])) or not all(np.array_equal(a,b) for a,b in zip(p[:2],ident[:2])):
        raise ValueError('Original/identity parity failure')
    durations,boundaries=choose_duration(tokens,groups,p[2][0]);mel,f0,pred,frame_ids=override.run(None,{**feed,OVERRIDE:durations})
    if np.any(f0>1) or not np.array_equal(pred,p[2]):raise ValueError('Lost native unvoiced style or altered natural prediction')
    counts=np.bincount(frame_ids[0],minlength=len(tokens));expected=durations[0].astype(int)
    if not np.array_equal(counts,expected) or mel.shape[-1]!=int(expected.sum()):raise ValueError('Override length regulator mismatch')
    # No post-render stretching, clipping or trimming; expected iSTFT endpoint.
    raw=vocode(voc,mel,f0);base_raw=vocode(voc,*base)
    if raw.size!=(expected.sum()-1)*HOP:raise ValueError('Unexpected waveform length')
    speech=balance(raw,'whisper');original=balance(base_raw,'whisper')
    if periodic(speech)>.10:raise ValueError('Whisper incorrectly periodic')
    # Exact output timeline resampling. No cutting. End residual is proven only
    # to be less than one native hop, and native output tail must be quiet.
    rendered=resample_poly(speech,147,80).astype(np.float32)
    planned=TOTAL*REHEARSAL_HOP;pad=planned-len(rendered)
    if not 0<=pad<round(HOP*REHEARSAL_SR/SR)+1:raise ValueError('Exact timeline mismatch')
    if db(rendered[-round(.025*REHEARSAL_SR):])>-55:raise ValueError('Nonquiet native tail; cannot pad')
    pcm=np.pad(rendered,(0,pad));
    if len(pcm)!=planned:raise ValueError('Wrong final sample count')
    # Independently inspect exact planned attacks and real PCM, including
    # interior rests. Native frame boundaries are exact, but acoustic decoder's
    # receptive field may smear attacks/release. Do not equate frames with
    # objectively verified syllable pronunciation or audible onset.
    for i,b in enumerate(boundaries):
        a=b['source_start']*REHEARSAL_HOP;z=b['source_end']*REHEARSAL_HOP;next_=boundaries[i+1]['source_start']*REHEARSAL_HOP if i+1<len(boundaries) else planned
        b.update(start_error_ms=float((b['start_native']*HOP/SR-a/REHEARSAL_SR)*1000),end_error_ms=float((b['end_native']*HOP/SR-z/REHEARSAL_SR)*1000),event_rms_db=db(pcm[a:z]),rest_rms_db=db(pcm[z:next_]))
        # rest interior beyond 25ms phoneme boundary context on each side.
        edge=round(.025*REHEARSAL_SR); interior=pcm[z+edge:next_-edge];b['rest_interior_rms_db']=db(interior)
    report=dict(source_sha256=SOURCE,source_fixture=FIXTURE,model_hashes=digests,native_token_durations=p[2][0].astype(int).tolist(),tokens=tokens,applied_token_durations=expected.tolist(),identity_probe_max_delta=0.0,identity_override_max_delta=0.0,actual_frame_token_counts=counts.tolist(),native_whisper_voiced_fraction=float(np.mean(f0>1)),wave_periodic_fraction=periodic(speech),actual_native_pcm_samples=int(raw.size),actual_resampled_samples=int(len(rendered)),terminal_silence_pad_samples=int(pad),final_rehearsal_pcm_samples=int(len(pcm)),expected_rehearsal_samples=int(planned),boundary_evidence=boundaries)
    (ROOT/'timed-native-report.json').write_text(json.dumps(report,indent=2,ensure_ascii=False));print(json.dumps(report,indent=2,ensure_ascii=False))
    write(ROOT/'timed-native-whisper-44100.wav',REHEARSAL_SR,np.int16(pcm*32767));
    original44=resample_poly(original,147,80); compare=np.concatenate([original44,np.zeros(REHEARSAL_SR*6//10),pcm]);write(ROOT/'timed-native-comparison.wav',REHEARSAL_SR,np.int16(compare*32767))
if __name__=='__main__':main()
