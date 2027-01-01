"""Experimental technique-only timing adapter. No production imports/side effects.

Input is explicitly reviewed text/phonemes + event timing. Sound generation is
strictly separate from the normal singers; no pitched or unreviewed technique
can fall through to speech. For a real score, compile reviewed technique events
at the same frame clock as all other stems and persist source hashes.
"""
from dataclasses import dataclass
import math
import numpy as np
from scipy.signal import correlate, resample_poly

SR=44100; HOP=512
VALID={'speech_whisper','speech_shout'}

@dataclass(frozen=True)
class Event:
    source_event_id: str
    technique: str
    start_frame: int
    end_frame: int
    lang: str
    text: str
    source_sha256: str
    pitch: None = None

    def __post_init__(self):
        if self.technique not in VALID or self.pitch is not None:
            raise ValueError('Not a reviewed unpitched technique event')
        if type(self.start_frame)!=int or type(self.end_frame)!=int or not 0<=self.start_frame<self.end_frame:
            raise ValueError('Invalid event interval')
        if not (isinstance(self.text,str) and self.text.strip() and isinstance(self.source_event_id,str) and self.source_event_id.strip() and self.lang in ('en','de')):
            raise ValueError('Missing supported reviewed text/identity')
        if not isinstance(self.source_sha256,str) or len(self.source_sha256)!=64 or any(c not in '0123456789abcdef' for c in self.source_sha256):
            raise ValueError('Missing source digest')


def periodic_fraction(audio, sr):
    """Independent waveform periodicity estimate, not the model-provided F0.
    Count only active windows, ignore pauses/consonants. Thresholds are
    deliberately conservative starting points, to calibrate on auditions.
    """
    audio=np.asarray(audio,dtype=float); n=round(.052*sr); stride=round(.020*sr)
    results=[]
    for i in range(0,len(audio)-n+1,stride):
        x=audio[i:i+n]; x=x-x.mean(); rms=np.sqrt(np.mean(x*x))
        if rms<10**(-49/20):continue
        # unbiased numerator normalized by the energy of the two overlapping windows
        a=round(sr/600);b=round(sr/80)
        num=correlate(x,x,mode='full',method='fft')[n-1+a:n+b]
        e=np.r_[0,np.cumsum(x*x)];lags=np.arange(a,b+1)
        den=np.sqrt(e[n-lags]*(e[n]-e[lags]))
        r=num/np.maximum(den,1e-10)
        # Single high peak not enough, require a local maximum away from boundaries.
        results.append(bool(np.any((r[1:-1]>.6)&(r[1:-1]>r[:-2])&(r[1:-1]>=r[2:]))))
    return (sum(results)/len(results) if results else None,len(results))


def validate_native_audio(audio,sr,technique,model_voiced_fraction):
    if technique not in VALID or type(sr) is not int or not 8000<=sr<=192000 or not math.isfinite(model_voiced_fraction) or not 0<=model_voiced_fraction<=1:raise ValueError('Invalid technique, rate or voicing evidence')
    audio=np.asarray(audio,dtype=np.float32)
    if audio.ndim!=1 or not np.isfinite(audio).all() or audio.size==0: raise ValueError('Invalid waveform')
    rms=float(np.sqrt(np.mean(audio*audio))); peak=float(np.max(abs(audio)))
    periodic,count=periodic_fraction(audio,sr)
    if peak>1 or rms<1e-4 or count<2:raise ValueError('Clip, silence, or inadequate evidence')
    if technique=='speech_whisper' and (model_voiced_fraction>.03 or periodic is None or periodic>.10):
        raise ValueError('Whisper incorrectly voiced')
    if technique=='speech_shout' and (model_voiced_fraction<.30 or periodic is None or periodic<.15):
        raise ValueError('Shout lacks voiced evidence')
    return {'rms_dbfs':20*math.log10(rms),'peak':peak,'wave_periodic_fraction':periodic,'active_windows':count}


def place_from_exact_timing(stem,event,pcm,sr):
    """For an already duration-conforming render, resample once and place exactly.
    Intentionally does not time stretch: mismatch is a review result. Production
    should native-control durations or adjust mel/F0 together before vocoder,
    after syllable alignment; no truncation of words or silent pitch fallback.
    """
    if stem.ndim!=1 or stem.dtype!=np.float32 or not np.isfinite(stem).all():raise ValueError('Invalid stem')
    pcm=np.asarray(pcm,dtype=np.float32)
    if pcm.ndim!=1 or not pcm.size or not np.isfinite(pcm).all() or np.max(abs(pcm))>1 or type(sr) is not int or not 8000<=sr<=192000:raise ValueError('Invalid speech output')
    if sr!=SR:
        f=math.gcd(sr,SR);pcm=resample_poly(pcm,SR//f,sr//f)
    if not np.isfinite(pcm).all() or np.max(abs(pcm))>1:raise ValueError('Invalid resampled speech output')
    a,b=event.start_frame*HOP,event.end_frame*HOP
    if b>stem.size or len(pcm)>b-a:raise ValueError('Speech output cannot fit reviewed interval; no cropping')
    if np.any(stem[a:b]):raise ValueError('Attempted speech overwrite')
    # Permit the natural phrase to finish slightly early but never by >1 hop.
    if b-a-len(pcm)>HOP:raise ValueError('Speech output misses reviewed duration; needs duration-aware synthesis')
    stem[a:a+len(pcm)]=pcm
    return {'start_sample':a,'end_sample':a+len(pcm),'end_pad_samples':b-a-len(pcm)}
