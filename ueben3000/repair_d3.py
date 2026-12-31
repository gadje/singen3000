# Repair-only copy of runtime/d3_native.py; optional per-group consonant cap.
"""D3-style native duration, pitch and variance reconstruction for reviewed syllable/score input.
The worker supplies explicitly reviewed note grids and phonemes.
No network: renderer installs seccomp before ONNX import. Score stays private.
"""
import renderer as r
from native_variance import NativeVariance
import numpy as np
import yaml, pathlib, json, ast, sys, hashlib, math
from scipy.signal import correlate
from scipy.io.wavfile import write

VOW=set('aa ae ah ao aw ax ay eh er ey ih iy ow oy uh uw oh'.split())

def aligned(weights,n):
    weights=np.asarray(weights,dtype=float); assert n>=len(weights)>0 and np.isfinite(weights).all(),(n,len(weights))
    weights=np.maximum(weights,0.01); extra=n-len(weights); x=weights/weights.sum()*extra; a=np.floor(x).astype(int); a[np.argsort(-(x-a))[:extra-a.sum()]]+=1; return (a+1).tolist()

class Native:
    def __init__(self, base, sp, kind):
        p=base/kind; c=yaml.safe_load((p/'dsconfig.yaml').read_text(encoding='utf-8-sig')); self.c=c; self.root=p
        ph=p/c['phonemes']; self.ph=json.loads(ph.read_text(encoding='utf-8-sig')) if ph.suffix=='.json' else {k:i for i,k in enumerate(ph.read_text().splitlines())}; self.langs=json.loads((p/c['languages']).read_text()) if c.get('use_lang_id') else {}
        opt=r.rt.SessionOptions(); opt.intra_op_num_threads=3;opt.inter_op_num_threads=1;opt.log_severity_level=3;opt.graph_optimization_level=r.rt.GraphOptimizationLevel.ORT_ENABLE_BASIC
        self.enc=r.rt.InferenceSession(str(p/c['linguistic']),opt,providers=['CPUExecutionProvider']); self.model=r.rt.InferenceSession(str(p/c['dur' if kind=='dsdur' else 'pitch']),opt,providers=['CPUExecutionProvider'])
        self.embed=None
        if 'spk_embed' in {x.name for x in self.model.get_inputs()}:
            speakers=c['speakers']; matches=[x for x in speakers if x==sp or x.split('/')[-1]==sp.split('/')[-1]]
            if not matches and len(speakers)==1:matches=speakers
            assert len(matches)==1,(kind,sp,speakers); q=p/(matches[0]+'.emb'); self.embed=np.fromfile(q,np.float32); assert self.embed.size>0
            self.speaker=matches[0]
        else:self.speaker='model_default'
    def encode(self,raw,feed):
        phones=[a if a in self.ph else 'en/'+a for a in raw]; assert all(a in self.ph for a in phones),set(phones)-self.ph.keys()
        d={'tokens':np.array([[self.ph[a] for a in phones]],np.int64),'languages':np.array([[self.langs.get('en',0) if a!='SP' else 0 for a in raw]],np.int64),**feed}
        return self.run(self.enc,d)
    def run(self,session,d):
        req={x.name for x in session.get_inputs()}; assert req<=d.keys(),req-d.keys(); return dict(zip([x.name for x in session.get_outputs()],session.run(None,{k:d[k] for k in req})))
    def speaker_feed(self,n):
        return {'spk_embed':np.tile(self.embed,(1,n,1))} if self.embed is not None else {}

class D3:
    def __init__(self,name):
        base,sp,_=r.VOICES[name]; self.v=r.Voice(name);self.dur=Native(base,sp,'dsdur');self.pitch=Native(base,sp,'dspitch'); self.fps=self.v.sr/self.v.hop; self.variance=NativeVariance(r.rt,base,sp,self.v.ac)
        expected={'Shisakune Symphonic':{'breathiness','voicing','tension'},'Shisakune Smooth':{'breathiness','voicing','tension'},'Kiiro Soft':{'tension'},'Alex Floarea Awaken':{'tension'},'TIGER Disco':set()}[name]
        assert set(self.variance.names)==expected, 'Missing/unexpected native variance controls'
        assert all(not model.langs or 'en' in model.langs for model in (self.dur,self.pitch)) and (not self.v.langs or 'en' in self.v.langs), 'English language mapping missing'
        assert not self.variance.names or not self.variance.lang or 'en' in self.variance.lang
        assert all((m.c['sample_rate'],m.c['hop_size'])==(self.v.sr,self.v.hop) for m in [self.dur,self.pitch]); print('native',name,'duration',self.dur.speaker,'pitch',self.pitch.speaker,flush=True)
    def synth(self,syllables,ph,steps=20,consonant_caps=None):
        # Natural score phrases, with an explicit half-second pre-roll. Align vowel onset to notation;
        # initial consonants from next syllable are budgeted in preceding group, not inserted on beat.
        fps=self.fps; first=round(syllables[0]['start']*fps); last=round(syllables[-1]['end']*fps); pad=round(.5*fps); start=first-pad; end=last+pad
        assert steps==20, 'Unapproved diffusion steps'
        for s in syllables:
            for token in ph[s['word'].lower()]:
                assert all(token in m.ph or 'en/'+token in m.ph for m in (self.v,self.dur,self.pitch)), 'Unsupported native phone'
                assert not self.variance.names or token in self.variance.ph or 'en/'+token in self.variance.ph, 'Unsupported native variance phone'
        group=[] # [start frame, phones, midi]; next start supplies the group grid
        midi=syllables[0]['notes'][0]['pitch']; group.append([start,['SP'],midi]);
        timeline=[]; cursor=start
        for s in syllables:
            a=round(s['start']*fps); b=round(s['end']*fps); p=ph[s['word'].lower()]; m=s['notes'][0]['pitch']; vs=[i for i,t in enumerate(p) if t in VOW or (t=='m' and p==['m'])]; assert vs
            iv=s['nucleus']; assert iv==vs[0], 'Reviewed nucleus disagrees with native timing'
            # Current group's consonants anticipate next note; if the score has a rest, introduce a proper pause.
            if cursor>start and a>cursor: group.append([cursor,['SP'],m]);
            group[-1][1]+=p[:iv]; group.append([a,p[iv:],m]);
            for nt in s['notes']:
                x=round(nt['start']*fps); z=round(nt['end']*fps); assert z>x
                timeline.append((x,z,nt['pitch']))
            cursor=b
        group.append([last,['SP'],timeline[-1][2]])
        gd=[b[0]-a[0] for a,b in zip(group,group[1:])]+[end-group[-1][0]]; assert min(gd)>0,(min(gd),first,last)
        raw=[p for _,ps,_ in group for p in ps]; wd=np.array([gd],np.int64); div=np.array([[len(ps) for _,ps,_ in group]],np.int64); midi_ph=np.array([[m for _,ps,m in group for p in ps]],np.int64)
        e=self.dur.encode(raw,{'word_div':div,'word_dur':wd}); pred=self.dur.run(self.dur.model,{**e,'ph_midi':midi_ph,'word_div':div,'word_dur':wd,**self.dur.speaker_feed(len(raw))})['ph_dur_pred'].reshape(-1); assert len(pred)==len(raw) and np.isfinite(pred).all()
        durations=[]; j=0
        for (group_start,ps,_),n in zip(group,gd):
            weights=pred[j:j+len(ps)]
            if ps[0]=='SP' and len(ps)>1:
                # Preserve native initial consonant duration; silence absorbs available lead-in.
                natural=np.maximum(1,np.rint(weights[1:])).astype(int).tolist()
                if sum(natural)>=n: natural=aligned(weights[1:],n-1)
                d=[n-sum(natural)]+natural
            else:
                # Preserve native consonant lengths rather than stretching them
                # across sustained vowels; bound their collective share only.
                vi=[k for k,t in enumerate(ps) if t in VOW]
                if not vi and ps[0]=='m':vi=[0]
                ci=[k for k in range(len(ps)) if k not in vi]
                if vi and ci:
                    cons=np.maximum(1,np.rint(weights[ci])).astype(int).tolist()
                    cap=min(n-len(vi),max(len(ci),round(.40*n)))
                    if consonant_caps and group_start in consonant_caps:
                        cap=min(cap,max(len(ci),consonant_caps[group_start]))
                    if sum(cons)>cap:cons=aligned(weights[ci],cap)
                    vd=aligned(weights[vi],n-sum(cons));d=[0]*len(ps)
                    for k,f in zip(ci,cons):d[k]=f
                    for k,f in zip(vi,vd):d[k]=f
                else:d=aligned(weights,n)
            durations+=d; j+=len(ps)
        n=sum(durations); assert n==end-start; pd=np.array([durations],np.int64)
        # Native note pitch timeline, including actual rests; note pitches on rests are held adjacent tones.
        nd=[]; nm=[]; nr=[]; cur=start; prev=timeline[0][2]
        for a,b,m in timeline:
            assert a>=cur,(a,cur)
            if a>cur:nd.append(a-cur);nm.append(prev);nr.append(True)
            nd.append(b-a);nm.append(m);nr.append(False);cur=b;prev=m
        if cur<end:nd.append(end-cur);nm.append(prev);nr.append(True)
        assert sum(nd)==n
        e=self.pitch.encode(raw,{'ph_dur':pd,'word_div':div,'word_dur':wd}); target=np.repeat(np.array(nm,np.float32),nd); native=self.pitch.run(self.pitch.model,{**e,'ph_dur':pd,'note_midi':np.array([nm],np.float32),'note_dur':np.array([nd],np.int64),'note_rest':np.array([nr],bool),'pitch':target.reshape(1,-1),'expr':np.ones((1,n),np.float32),'retake':np.ones((1,n),bool),'steps':np.array(steps,np.int64),**self.pitch.speaker_feed(n)})['pitch_pred'].reshape(-1)
        assert native.size==n and np.isfinite(native).all(); assert (-12<native.min() and native.max()<140),(native.min(),native.max())
        # D3: retain native transitions at note edges, halve deviations on sustained vowel interiors.
        scale=np.ones(n,np.float32); pos=0
        for dur,rest in zip(nd,nr):
            if not rest:
                edge=max(1,min(round(.07*fps),dur//3)); weight=np.minimum(1,np.minimum(np.arange(dur),np.arange(dur)[::-1])/edge); scale[pos:pos+dur]=1-.5*weight
            pos+=dur
        final=target+scale*(native-target)
        f0=(440*2**((final-69)/12)).astype(np.float32)
        ph_frames=np.repeat(np.array(raw),durations); f0[ph_frames=='SP']=0
        phones=[p if p in self.v.ph else 'en/'+p for p in raw]; assert all(p in self.v.ph for p in phones); langs=[self.v.langs.get('en',0) if p!='SP' else 0 for p in raw]
        controls,variance_report=self.variance.synth(phones,durations,f0,steps=steps)
        assert set(controls)==set(self.variance.names) and all(np.asarray(x).shape==(1,n) and np.isfinite(x).all() for x in controls.values()), 'Invalid native acoustic controls; no zero fallback'
        audio=self.v.synth(phones,durations,f0,langs,steps=steps,controls=controls); assert np.isfinite(audio).all()
        # Smooth only outer pre/post-roll boundaries, never chop a sung note/consonant at its written end.
        fade=min(round(.02*self.v.sr),len(audio)//2); audio[:fade]*=np.linspace(0,1,fade);audio[-fade:]*=np.linspace(1,0,fade)
        report={**variance_report,'start_frame':start,'end_frame':end,'native_pitch_std_semitones':float(np.std(native-target)),'d3_pitch_std_semitones':float(np.std(final-target)),'duration_predictor_calls':1,'pitch_predictor_calls':1,'phonemes':len(raw),'frames':n,'peak':float(np.max(np.abs(audio)))}
        return audio,start*self.v.hop,report


