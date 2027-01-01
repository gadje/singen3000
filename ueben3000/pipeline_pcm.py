"""Independent PCM gates, used offline and on the persistent renderer."""
import math
import numpy as np
from scipy.io.wavfile import read
from scipy.signal import correlate
from pipeline import require
from job_format import note_grid
from native_repair import scan

def short_ok(x,hz,sr):
    # A short note needs enough central samples for at least three periods.
    # Otherwise there is no reliable pitch decision and it stays flagged.
    n=len(x);margin=n//8;y=x[margin:n-margin].astype(np.float64);period=sr/hz
    if len(y)<3*period or float(np.sqrt(np.mean(y*y)))<=.001:return False
    y-=y.mean();a=correlate(y,y,method='fft')[len(y)-1:]
    lo=max(1,round(period*.82));hi=min(len(a)-1,round(period*1.2))
    if hi<=lo or a[0]<=0:return False
    lag=lo+int(np.argmax(a[lo:hi+1]))
    return abs(1200*math.log2(sr/lag/hz))<=100 and a[lag]/a[0]>=.20

def pcm_check(output,job,report):
    """Independent checks on decoded PCM, including previously skipped notes and rests."""
    from runtime.rest_cleanup import rest_envelope
    sr=job['sample_rate'];hop=job['hop_size'];reports=[]
    for part,r in zip(job['parts'],report['parts'],strict=True):
        rate,pcm=read(output/r['file']);require(rate==sr and pcm.ndim==1 and pcm.dtype==np.int16 and len(pcm)==job['frames_total']*hop,'Incorrect PCM alignment')
        x=pcm.astype(np.float32)/32767;notes=note_grid(part);sustained=scan(x,part)
        require(sustained==r['sustained_flags'],'Native sustained report does not match actual PCM')
        short=[];checked=0
        for i,n in enumerate(notes):
            a,b=n['start_frame'],n['end_frame']
            if b-a<24:
                checked+=1
                if not short_ok(x[a*hop:b*hop],440*2**((n['midi']-69)/12),sr):short.append(i)
        env=rest_envelope(len(x),[{'start':n['start_frame']*hop/sr,'end':n['end_frame']*hop/sr} for n in notes],sr)
        rest_noise=int(np.count_nonzero(np.abs(pcm[env==0].astype(np.int32))>1))
        # Detect gross discontinuities at score boundaries, not ordinary
        # waveform slope or the expected consonant/release margin.
        jump=np.abs(np.diff(x));bad_connections=[]
        for i,n in enumerate(notes):
            edges=(n['start_frame']*hop,n['end_frame']*hop)
            if any(0<e<len(x) and jump[e-1]>.22 for e in edges):bad_connections.append(i)
        reports.append({'part':part['part'],'notes':len(notes),'sustained_flags':sustained,
                        'short_checked':checked,'short_flags':short,'rest_noise_samples':rest_noise,
                        'connection_flags':bad_connections,'peak':float(np.max(np.abs(x)))})
    return reports

