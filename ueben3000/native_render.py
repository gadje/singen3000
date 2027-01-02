"""Render approved native syllable windows into the reviewed score time grid."""
import numpy as np
from scipy.ndimage import gaussian_filter1d

FPS=44100/512
SR=44100
HOP=512

def prepare(part):
    syllables=[]; ph={}
    for i,syl in enumerate(part['syllables']):
        ident='syllable'+str(i)
        notes=[{'start':n['start_frame']/FPS,'end':n['end_frame']/FPS,'pitch':n['midi'],'gain':n.get('gain',1.)} for n in syl['notes']]
        syllables.append({'start':notes[0]['start'],'end':notes[-1]['end'],'word':ident,'nucleus':syl['nucleus'],'notes':notes})
        ph[ident]=syl['phonemes']
    return syllables,ph

def phrases(syllables):
    out=[]
    for s in syllables:
        if not out or s['start']-out[-1][-1]['end']>.25: out.append([])
        out[-1].append(s)
    return out

def windows(group,bars):
    """Complete reviewed syllables only, including overlap in the 35s limit."""
    n=len(group)
    if group[-1]['end']-group[0]['start']<=35:
        return [(0,n,0,n)]
    def context(i,k): return max(0,i-2),min(n,k+2)
    def fits(i,k):
        lo,hi=context(i,k)
        return group[hi-1]['end']-group[lo]['start']<=35
    cuts=[0]
    while cuts[-1]<n:
        i=cuts[-1]
        if fits(i,n): cuts.append(n); break
        candidates=[k for k in range(i+1,n) if fits(i,k)]
        # Fail before any inference if there is no complete safe context window.
        if not candidates: raise ValueError('No safe bounded native syllable context')
        def cost(k):
            t=group[k]['start']
            return abs(t-group[i]['start']-27)*.18+min((abs(t-b) for b in bars),default=0)
        cuts.append(min(candidates,key=cost))
    return [(i,k,*context(i,k)) for i,k in zip(cuts,cuts[1:])]

def render_part(model,part,total,bars,rest_envelope):
    syllables,ph=prepare(part)
    notes=[n for s in syllables for n in s['notes']]
    y=np.zeros(total,dtype=np.float32); qa=[]
    fade=round(.055*SR)
    for group in phrases(syllables):
        planned=windows(group,bars)
        for i,k,lo,hi in planned:
            audio,x,q=model.synth(group[lo:hi],ph,steps=20)
            audio=np.asarray(audio,dtype=np.float32)
            if audio.ndim!=1 or not np.isfinite(audio).all() or len(audio)!=q['frames']*HOP or x!=q['start_frame']*HOP:
                raise ValueError('Native audio timeline invalid')
            left=max(0,x if i==0 else round(group[i]['start']*SR)-fade)
            right=min(total,x+len(audio) if k==len(group) else round(group[k]['start']*SR)+fade)
            if not x<=left<right<=x+len(audio): raise ValueError('Native audio does not cover reviewed crossfade')
            seg=audio[left-x:right-x]
            w=np.ones(len(seg),np.float32)
            # Do not let two adjacent crossfades overlap within a short window.
            if (i>0 or k<len(group)) and len(seg)<2*fade*(int(i>0)+int(k<len(group))):
                raise ValueError('Native window too short for complementary crossfade')
            if i>0:w[:2*fade]=np.linspace(0,1,2*fade,dtype=np.float32)
            if k<len(group):w[-2*fade:]=np.linspace(1,0,2*fade,dtype=np.float32)
            y[left:right]+=seg*w
            qa.append({**q,'bounded_native_context':{'syllable_range':[i,k],'context_range':[lo,hi],'crossfade_seconds':.11 if len(planned)>1 else 0}})
    # Preserve explicit reviewed score gains with the same continuous smoothing
    # used in the approved native render. Normalise independently per role.
    if any(n['gain']!=1 for n in notes):
        gf=np.ones((total+HOP-1)//HOP+1,dtype=np.float32)
        for n in notes:gf[round(n['start']*FPS):round(n['end']*FPS)]=n['gain']
        gf=gaussian_filter1d(gf,2.0)
        y*=np.interp(np.arange(total)/HOP,np.arange(len(gf)),gf).astype(np.float32)
    peak=float(np.max(np.abs(y)))
    if not .005<peak<5: raise ValueError('Native render silent or invalid peak')
    mids=[]
    for n in notes:
        a,b=n['start'],n['end']; seg=y[round((a+(b-a)*.30)*SR):round((a+(b-a)*.72)*SR)]
        if not len(seg): raise ValueError('Empty note analysis')
        mids.append(float(np.sqrt(np.mean(seg*seg))))
    level=float(np.median(mids));gain=min(8.,.86/peak,.12/max(level,1e-5));y*=gain
    envelope=rest_envelope(total,notes,SR)
    for note in notes:
        a,b=round(note['start']*SR),round(note['end']*SR)
        if not np.all(envelope[a:b]==1): raise ValueError('Rest cleanup attenuates a written note')
    y*=envelope
    if not np.isfinite(y).all():raise ValueError('Nonfinite native render')
    return y,qa,peak,gain,level
