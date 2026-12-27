"""Conservative score-aware rest cleanup; never attenuate written note intervals."""
import numpy as np
SR=44100
def rest_envelope(n, notes, sr=SR, lead=.19, release=.15, ramp=.065):
    """Unity during score notes and reserved consonant/release margins.
    Raised-cosine transitions only in unoccupied rests; zero in their interiors."""
    mask=np.zeros(n,np.float32)
    merged=[]
    for nt in sorted(notes,key=lambda s:s['start']):
        a=max(0,round((nt['start']-lead)*sr)); b=min(n,round((nt['end']+release)*sr))
        if merged and a<=merged[-1][1]: merged[-1]=(merged[-1][0],max(b,merged[-1][1]))
        else:merged.append((a,b))
    p=round(ramp*sr)
    for a,b in merged:
        mask[a:b]=1
        l=max(0,a-p);e=min(n,b+p)
        if a>l:
            x=(np.arange(l,a)-a+p)/p
            mask[l:a]=np.maximum(mask[l:a],.5-.5*np.cos(np.pi*x))
        if e>b:
            x=(np.arange(b,e)-b)/p
            mask[b:e]=np.maximum(mask[b:e],.5+.5*np.cos(np.pi*x))
    return mask
