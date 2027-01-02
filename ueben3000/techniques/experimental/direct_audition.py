"""Original IPA nonsense speech audition. Independent NumPy ONNX adapter.
Tiny-TTS exact rev 9ead9b0c1d67386d8ba3f388bac7ce143866509b, Apache-2.0 weights.
No external inference or third-party source code import. Input tokens exact.
"""
from pathlib import Path
import json, hashlib, subprocess, time
import numpy as np
import onnxruntime as rt
from scipy.io.wavfile import write, read
from scipy.signal import correlate
from direct_phonemes import PhoneEvent, encode_event
ROOT=Path(__file__).parent; SR=24000; HOP=256; VH=64; FFT=1024
PINNED={'am.int8.onnx':'abbcfa4dc48a5f1986c97a3964894e417db7fd638e8dca6d6b9c73ac982bf7d1','voc.int8.onnx':'b70f23eb49e5776ddf75971c602cad8c1b4260acde95a5440ed92158ea234ddf','meta.json':'fcd72a1acff43665fb024ecf4e8421035c9fff8519edda0687af3f8d0c4e66a8','styles.json':'eea8959892353accbec6f6757a36ebd399d77f250cba1078a9a7f8615795d7e4'}
for name,expected in PINNED.items():
    if hashlib.sha256((ROOT/'model'/name).read_bytes()).hexdigest()!=expected:raise ValueError('Unverified audition artifact '+name)
META=json.loads((ROOT/'model/meta.json').read_text()); STYLE=json.loads((ROOT/'model/styles.json').read_text()); SID={s:i for i,s in enumerate(META['symbols'])}; LOCK=hashlib.sha256(json.dumps(SID,ensure_ascii=False,sort_keys=True,separators=(',',':')).encode()).hexdigest(); WIN=np.hanning(FFT+1)[:-1].astype(np.float32)
# Entirely original unrelated phonetic exercise, no score or musical pattern.
SYLLABLES=['kʁɑʃ','ŋuː','fɛθ','tʃə','ɡɾɔx','ʔa','zɪç']
def source_stft(f0):
    n=f0.size; v=f0>1; ix=np.arange(n)
    if n<3:raise ValueError('Too short')
    if v.any():
        previous=np.maximum.accumulate(np.where(v,ix,-1));following=np.minimum.accumulate(np.where(v,ix,n)[::-1])[::-1]; held=f0[np.where(previous>=0,previous,np.minimum(following,n-1))]
        at=np.arange((n-1)*HOP)/HOP; hz=np.interp(at,ix,held); gate=np.interp(at,ix,v); phase=np.remainder(2*np.pi*np.cumsum(hz/SR),2*np.pi); k=np.maximum(1,np.ceil(.5*SR/np.maximum(hz,20))-1); den=np.sin(phase/2); wave=(np.where(abs(den)<1e-4,k,np.sin((k+.5)*phase)/np.maximum(2*den,1e-8)-.5)*gate/256).astype(np.float32)
    else:wave=np.zeros((n-1)*HOP,np.float32)
    x=np.lib.stride_tricks.sliding_window_view(np.pad(wave,FFT//2,mode='reflect'),FFT)[::VH];return np.fft.rfft(x*WIN).T.astype(np.complex64)[None]
def inverse(spec):
    n=spec.shape[-1]; y=np.zeros((n-1)*VH+FFT); w=np.zeros_like(y)
    for i,fr in enumerate(np.fft.irfft(spec[0].T,n=FFT)*WIN):
        a=i*VH;y[a:a+FFT]+=fr;w[a:a+FFT]+=WIN**2
    return (y/np.maximum(w,1e-10))[FFT//2:-FFT//2].astype(np.float32)
def ses(name):
    opt=rt.SessionOptions();opt.intra_op_num_threads=1;opt.inter_op_num_threads=1
    return rt.InferenceSession(str(ROOT/'model'/name),sess_options=opt,providers=['CPUExecutionProvider'])
def generate(am,voc,voice,style):
    # Transfer style to a lower base speaker is experimental; the checkpoint's learned male prompt stays unchanged.
    styledata=STYLE['prompts']['malay_male'][style]; ids=[]
    for i,sy in enumerate(SYLLABLES):
        e=PhoneEvent('0'*64,str(i),i*30,i*30+30,'speech_'+('whisper' if style=='whisper' else 'shout'),tuple(sy)); ids.extend(encode_event(e,SID,inventory_sha256=LOCK)); ids.append(SID[' ']);
    ids.pop()
    # A model-owned whisper tag is added outside the source phoneme contract.
    if style=='whisper':ids=[SID['<burst>'],SID['<hushed_whisper>']]+ids
    v=np.asarray(styledata['style'],np.float32); v[-1]=v[-1] or STYLE['human'].get('malay_male',0)
    noise=np.random.default_rng(42).standard_normal((1,len(ids),3)).astype(np.float32)
    mel,f0=am.run(None,{'phonemes':np.array([ids],np.int64),'speaker':np.array([META['speakers'].index(voice)],np.int64),'language':np.array([META['langs'].index('de')],np.int64),'style':v[None],'noise':noise,'guide':np.array([styledata['guide']],np.float32)})
    src=source_stft(f0[0]);r,i=voc.run(None,{'mel':mel,'f0':f0,'src_re':src.real.copy(),'src_im':src.imag.copy()}); audio=inverse(r+1j*i)
    if not np.isfinite(audio).all():raise ValueError('Bad output')
    return audio, f0

def periodic(a):
    a=np.asarray(a,dtype=float);n=round(.052*SR);stride=round(.02*SR);r=[];lo=round(SR/600);hi=round(SR/70)
    for k in range(0,len(a)-n+1,stride):
        x=a[k:k+n];x-=x.mean()
        if np.sqrt(np.mean(x*x))<10**(-49/20):continue
        num=correlate(x,x,mode='full',method='fft')[n-1+lo:n+hi];en=np.r_[0,np.cumsum(x*x)];lags=np.arange(lo,hi+1);rho=num/np.maximum(np.sqrt(en[n-lags]*(en[n]-en[lags])),1e-10);r.append(bool(np.any((rho[1:-1]>.6)&(rho[1:-1]>rho[:-2])&(rho[1:-1]>=rho[2:]))))
    return sum(r)/len(r) if r else None

def balance(a,style):
    goal=-27 if style=='whisper' else -16; rms=np.sqrt(np.mean(a*a)); gain=min(.92/max(abs(a)),10**(goal/20)/max(rms,1e-8)); return (a*gain).astype(np.float32)
def save(name,a):write(ROOT/name,SR,np.int16(a*32767))

def lowered(wav,semitones):
    # Lower actual voice's spectral envelope and pitch, with duration maintained.
    # This never creates the style; source already genuinely whispers or shouts.
    save('shift-input.wav',wav);factor=2**(semitones/12)
    subprocess.run(['ffmpeg','-hide_banner','-loglevel','error','-y','-i',str(ROOT/'shift-input.wav'),'-af',f'rubberband=pitch={factor}:formant=shifted:pitchq=quality',str(ROOT/'shift-output.wav')],check=True)
    _,w=read(ROOT/'shift-output.wav');return w.astype(np.float32)/32768

def main():
    a=ses('am.int8.onnx');v=ses('voc.int8.onnx');report=[];clips=[];outputs={}
    for voice in ['malay_female','malay_male','Algieba','Algenib','Iapetus']:
        for style in ('whisper','shouting'):
            t=time.monotonic();w,f0=generate(a,v,voice,style);w=balance(w,style);key=(voice,style);outputs[key]=(w,f0)
            row=dict(voice=voice,style=style,duration=len(w)/SR,model_voiced_fraction=float(np.mean(f0>1)),native_voiced_hz_median=float(np.median(f0[f0>1])) if np.any(f0>1) else None,wave_periodic_fraction=periodic(w),rms_db=float(20*np.log10(np.sqrt(np.mean(w*w)))),peak=float(np.max(abs(w))),elapsed=time.monotonic()-t); report.append(row);save(voice+'-'+style+'.wav',w)
    # Audition: original man; deeper registered voice using learned prompt;
    # original man lowered by 4 semitones, for a comparison not automatically accepted.
    for speaker in ('malay_male','Algieba','Algenib'):
        for style in ('whisper','shouting'):clips.extend([outputs[(speaker,style)][0],np.zeros(SR//2)])
    for style in ('whisper','shouting'):
        w,f0=outputs[('malay_male',style)];s=balance(lowered(w,-4),style); save('male-minus4-'+style+'.wav',s);clips.extend([s,np.zeros(SR//2)]);report.append(dict(voice='malay_male spectral/pitch shift -4 semitones',style=style,duration=len(s)/SR,wave_periodic_fraction=periodic(s),peak=float(np.max(abs(s))),rms_db=float(20*np.log10(np.sqrt(np.mean(s*s))))))
    save('direct-audition.wav',np.concatenate(clips));(ROOT/'direct-report.json').write_text(json.dumps({'ipa':SYLLABLES,'supported_ipa_symbols':list(SID)[list(SID).index(' '):],'unsupported_examples':[s for s in ('ǀ','ǃ','ǂ','ǁ','ʙ','ʀ','ɬ','ɮ','ɸ') if s not in SID],'rows':report},ensure_ascii=False,indent=2));print(json.dumps(report,indent=2))
if __name__=='__main__':main()
