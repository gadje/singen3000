"""Bounded same-bank repairs of explicitly reviewed syllables; never waive QA."""
import numpy as np
from scipy.signal import butter, sosfiltfilt
from native_render import prepare, phrases, SR, HOP, FPS
from render_job import check_voiced_runs
from job_format import note_grid

def scan(stem, part):
    """Same strict gate as the original render, on the actual quantised samples."""
    flags=[]
    for i,n in enumerate(note_grid(part)):
        a,b=n['start_frame'],n['end_frame']
        try:
            check_voiced_runs(stem[a*HOP:b*HOP], [[b-a,440*2**((n['midi']-69)/12)]], SR,HOP,part['part'])
        except ValueError as exc:
            if b-a<24: raise
            if str(exc).endswith('silent sustained note'):reason='silent'
            elif str(exc).endswith('sustained note failed pitch/periodicity check'):reason='pitch-or-periodicity'
            else:raise
            flags.append({'note_index':i,'reason':reason})
    return flags

def ids(flags):return {x['note_index'] for x in flags}
def rms(a):return float(np.sqrt(np.mean(np.square(a,dtype=np.float64))))

def quantize(y):
    if not np.isfinite(y).all() or np.max(np.abs(y))>.90:raise ValueError('Repair exceeds peak or finite limits')
    return np.rint(y*32767).astype(np.int16).astype(np.float32)/32767

def checked_audio(model,syllables,phones,expected,caps=None):
    if caps:
        a,x,q=model.synth(syllables,phones,steps=20,consonant_caps=caps)
    else:
        a,x,q=model.synth(syllables,phones,steps=20)
    a=np.asarray(a,dtype=np.float32)
    if a.ndim!=1 or not np.isfinite(a).all() or len(a)!=q['frames']*HOP or x!=q['start_frame']*HOP:
        raise ValueError('Invalid native repair timeline')
    if (q.get('duration_predictor_calls'),q.get('pitch_predictor_calls'),q.get('variance_predictor_calls'))!=(1,1,int(bool(expected))) or set(q.get('variance_parameters',[]))!=set(expected):
        raise ValueError('Invalid native repair controls')
    return a,x,q

def clipped_notes(notes,a,b):
    # Clip only existing reviewed notes to exact frame intervals for inference
    # context. No new pitch, onset, rest, or lyric enters the saved score.
    out=[]
    for n in notes:
        l=max(a,round(n['start']*FPS));r=min(b,round(n['end']*FPS))
        if r>l:out.append({**n,'start':l/FPS,'end':r/FPS})
    if not out or round(out[0]['start']*FPS)!=a or round(out[-1]['end']*FPS)!=b:
        raise ValueError('Hum context must be entirely covered by reviewed notes')
    if any(round(x['end']*FPS)!=round(y['start']*FPS) for x,y in zip(out,out[1:])):
        raise ValueError('Hum context contains a score rest')
    return out

def hum_window(model,notes,a,b,expected):
    # Reviewed isolated /m/ only, TIGER Disco same-bank closed /uw/ treatment.
    ns=clipped_notes(notes,a,b)
    sy={'word':'repairhum','start':a/FPS,'end':b/FPS,'nucleus':0,'notes':ns}
    raw,x,q=checked_audio(model,[sy],{'repairhum':['uw']},expected)
    l=a*HOP-x;r=b*HOP-x
    if not 0<=l<r<=len(raw):raise ValueError('Hum output does not cover timeline')
    z=sosfiltfilt(butter(4,950,fs=SR,output='sos'),raw)[l:r].astype(np.float32)
    level=rms(z)
    if not np.isfinite(level) or level<.0005:raise ValueError('Native closed vowel inaudible')
    z*=.041/level
    return z,q

def hum_candidate(model,sy,expected,seconds=3.8,offset=0):
    a=round(sy['start']*FPS);b=round(sy['end']*FPS)
    width=max(25,round(seconds*FPS));overlap=12
    y=np.zeros((b-a)*HOP,np.float32);qa=[];pos=a
    while pos<b:
        # First boundary offset allows alternate native context for troublesome
        # pitches; later windows always overlap the preceding window 12 frames.
        stop=min(b,pos+width+(offset if pos==a else 0))
        if stop<b and b-stop<=2*overlap:stop=b
        z,q=hum_window(model,sy['notes'],pos,stop,expected);qa.append(q)
        f=min(overlap*HOP,len(z)//2);w=np.ones(len(z),np.float32)
        if pos>a:w[:f]=np.sin(np.linspace(0,np.pi/2,f))**2
        if stop<b:w[-f:]=np.cos(np.linspace(0,np.pi/2,f))**2
        y[(pos-a)*HOP:(stop-a)*HOP]+=z*w
        if stop==b:break
        pos=stop-overlap
    return a*HOP,b*HOP,y,qa

def splice(y,a,b,z,fade):
    if not 0<=a<b<=len(y) or len(z)!=b-a:raise ValueError('Invalid splice')
    f=min(fade,len(z)//4)
    if f<1:raise ValueError('Repair window too short')
    w=np.ones(len(z),np.float32);w[:f]=np.sin(np.linspace(0,np.pi/2,f))**2;w[-f:]=w[:f][::-1]
    result=y.copy();result[a:b]=y[a:b]*(1-w)+z*w
    return quantize(result)

def repair_part(stem,part,voice,model,pr,rest_envelope,max_transition_attempts=12,*,context_only=False):
    """Use complete reviewed syllable contexts and keep only strict improvements.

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

    if context_only:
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

    # Whole documented isolated /m/ syllables only. Never substitute arbitrary
    # consonants or lyric vowels. Validate mixed contexts using original score.
    if voice=='TIGER Disco':
        for s in syllables:
            targets={i for i in ids(bad) if mapping[i] is s}
            if not targets or phones[s['word']]!=['m']:continue
            for window,offset in [(3.8,0),(2.7,0),(3.8,-19)]:
                try:
                    a,b,z,qa=hum_candidate(model,s,expected,window,offset)
                    z=dynamics(a,b,z)
                    candidate=splice(y,a,b,z,round(.04*SR))
                    if accept(candidate,targets,'same-bank-hum',qa,{'window_seconds':window,'offset_frames':offset}):break
                except (ValueError,AssertionError):continue
            # A stubborn note may need shorter clipped adjacent context, but no
            # extra notes are invented: all segments come from this same hum.
            for ix in sorted(targets&ids(bad)):
                n=notes[ix]
                for context in (.12,.28,.45):
                    l=max(round(s['start']*FPS),n['start_frame']-round(context*FPS))
                    h=min(round(s['end']*FPS),n['end_frame']+round(context*FPS))
                    if h-l>round(3.8*FPS):continue
                    try:
                        z,q=hum_window(model,s['notes'],l,h,expected)
                        z=dynamics(l*HOP,h*HOP,z)
                        candidate=splice(y,l*HOP,h*HOP,z,round(context*.8*SR))
                        if accept(candidate,{ix},'same-bank-hum-context',[q],{'context_seconds':context}):break
                    except (ValueError,AssertionError):continue

    # Actual late/native consonant transitions. Try only flagged syllables and
    # cap the consonant allocation, retaining every phone and native graph.
    env=rest_envelope(len(y),all_notes,SR)
    attempts=0
    for ix in sorted(ids(bad)):
        if ix not in ids(bad):continue
        target=mapping[ix];ph=phones[target['word']]
        group=next(g for g in groups if any(s is target for s in g));gidx=next(i for i,s in enumerate(group) if s is target)
        # Native synthesis puts the following syllable's initial consonants in
        # the previous contiguous vowel group. A lone vowel can therefore have
        # a real late-consonant defect even though its own phone list has one.
        lead=(gidx+1<len(group) and group[gidx+1]['nucleus']>0 and
              round(group[gidx+1]['start']*FPS)==round(target['end']*FPS))
        if len(ph)==1:
            from job_format import VOWELS
            if ph[0] not in VOWELS or not lead:continue
            plans=[(3,.10),(4,.07),(2,.04)]
        else:plans=[(3,.18),(4,.15),(2,.12)]
        for breadth,cap in plans:
            if attempts>=max_transition_attempts:break
            lo=max(0,gidx-breadth);hi=min(len(group),gidx+breadth+1);ctx=group[lo:hi]
            if ctx[-1]['end']-ctx[0]['start']>35:continue
            nt=notes[ix];cap_frames=max(1,round(min(cap,(nt['end_frame']-nt['start_frame'])/FPS*.22)*FPS))
            caps={round(target['start']*FPS):cap_frames}
            attempts+=1
            try:
                audio,x,q=checked_audio(model,ctx,phones,expected,caps)
                left=max(0,round((group[max(0,gidx-1)]['start']-.03)*SR))
                right=min(len(y),round((group[min(len(group)-1,gidx+1)]['end']+.03)*SR))
                if not x<=left<right<=x+len(audio):continue
                z=audio[left-x:right-x].copy()*pr['gain']*env[left:right]
                z=dynamics(left,right,z)
                z*=min(1.35,max(.75,rms(y[left:right])/max(rms(z),1e-6)))
                candidate=splice(y,left,right,z,round(.09*SR))
                if accept(candidate,{ix},'native-consonant-cap',[q],{'cap_frames':cap_frames,'context_syllables':[lo,hi]}):break
            except (ValueError,AssertionError):continue
        if attempts>=max_transition_attempts:break
    if not ids(bad)<=initial:raise AssertionError('Repair introduced a new flag')
    return y,bad,report

