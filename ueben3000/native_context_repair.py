"""One opt-in exact native context repair. Original pinned repair is untouched."""
import numpy as np
from native_render import prepare,phrases,SR,HOP,FPS
from native_repair import scan,ids,checked_audio,splice
from job_format import note_grid

def repair_part(stem,part,voice,model,pr,rest_envelope,max_transition_attempts=12):
    """Separate opt-in context-only repair, preserving approved native source files.

    All returned flags are recomputed from PCM, not inferred from the number of
    attempted patches. Original waveform, report and notes remain immutable.
    """
    y=stem.astype(np.float32).copy();bad=scan(y,part);initial=ids(bad)
    if ids(pr['sustained_flags'])!=initial:
        raise ValueError('Saved report differs from independently checked PCM')
    if not bad:return y,bad,[]
    syllables,phones=prepare(part);groups=phrases(syllables)
    notes=note_grid(part); mapping={}; k=0
    for s in syllables:
        for _ in s['notes']:mapping[k]=s;k+=1
    expected=list(model.variance.names);report=[]
    all_notes=[n for s in syllables for n in s['notes']]
    gf=None
    if any(n['gain']!=1 for n in all_notes):
        from scipy.ndimage import gaussian_filter1d
        gf=np.ones((len(y)+HOP-1)//HOP+1,dtype=np.float32)
        for n in all_notes:gf[round(n['start']*FPS):round(n['end']*FPS)]=n['gain']
        gf=gaussian_filter1d(gf,2.0)
    def dynamics(a,b,z):
        if gf is not None:z*=np.interp(np.arange(a,b)/HOP,np.arange(len(gf)),gf).astype(np.float32)
        return z
    def accept(candidate,targets,kind,native,context):
        nonlocal y,bad
        new=scan(candidate,part)
        if ids(new)<ids(bad) and (ids(bad)-ids(new))&targets:
            report.append({'kind':kind,'before':sorted(ids(bad)),'after':sorted(ids(new)),'context':context,'native':native})
            y=candidate;bad=new
            return True
        return False

    # One distinct family of candidates, not a replay of consonant caps.
    # A complete existing syllable can have a pitch failure even with no
    # neighboring consonant. Re-synthesise exact phonemes with bounded
    # alternative phrase context, retaining native prediction and dynamics.
    env=rest_envelope(len(y),all_notes,SR);attempts=0
    for ix in sorted(ids(bad)):
        if ix not in ids(bad):continue
        target=mapping[ix];group=next(g for g in groups if any(s is target for s in g));gidx=next(i for i,s in enumerate(group) if s is target)
        seen=set();nt=notes[ix];left=nt['start_frame']*HOP;right=nt['end_frame']*HOP
        for before,after in [(1,1),(2,2),(0,0),(3,1),(1,3)]:
            lo=max(0,gidx-before);hi=min(len(group),gidx+after+1);ctx=group[lo:hi]
            if (lo,hi) in seen or ctx[-1]['end']-ctx[0]['start']>35:continue
            if attempts>=max_transition_attempts:break
            seen.add((lo,hi));attempts+=1
            try:
                audio,x,q=checked_audio(model,ctx,phones,expected)
                if not x<=left<right<=x+len(audio):continue
                z=audio[left-x:right-x].copy()*pr['gain']*env[left:right]
                z=dynamics(left,right,z)
                # No changes outside the original target note, no time or
                # pitch manipulation, no gain boost, no phone replacement.
                candidate=splice(y,left,right,z,round(.025*SR))
                if accept(candidate,{ix},'native-context-window',[q],{'context_syllables':[lo,hi],'patch_frames':[nt['start_frame'],nt['end_frame']]}):break
            except (ValueError,AssertionError):continue
        if attempts>=max_transition_attempts:break
    if not ids(bad)<=initial:raise AssertionError('Repair introduced a new flag')
    return y,bad,report

