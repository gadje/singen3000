"""Use the exact voicebank's native variance predictor, when its acoustic model
requires any predicted variance input. A zero value is not a neutral substitute.
No network or fallback prediction; callers provide local validated native models.
"""
import numpy as np
from pathlib import Path
import json,yaml,hashlib
CONTROL_ORDER=('energy','breathiness','voicing','tension','falsetto')
class NativeVariance:
    def __init__(self, runtime, base, speaker, acoustic):
        self.runtime=runtime
        expected={i.name for i in acoustic.get_inputs()}&set(CONTROL_ORDER)
        self.names=[];self.files={};self.speaker=None
        if not expected:return
        path=Path(base)/'dsvariance'
        c=yaml.safe_load((path/'dsconfig.yaml').read_text(encoding='utf-8-sig'))
        self.names=[k for k in CONTROL_ORDER if c.get('predict_'+k,False)]
        assert set(self.names)==expected,(self.names,expected)
        assert not set(self.names)-{'breathiness','voicing','tension'},self.names
        self.c=c;self.path=path
        ph=path/c['phonemes']
        self.ph=json.loads(ph.read_text(encoding='utf-8-sig')) if ph.suffix=='.json' else {k:i for i,k in enumerate(ph.read_text().splitlines())}
        langfile=path/c['languages'] if c.get('use_lang_id') else None
        self.lang=json.loads(langfile.read_text(encoding='utf-8-sig')) if langfile else {}
        opt=runtime.SessionOptions();opt.intra_op_num_threads=3;opt.inter_op_num_threads=1;opt.log_severity_level=3;opt.graph_optimization_level=runtime.GraphOptimizationLevel.ORT_ENABLE_BASIC
        fenc=path/c['linguistic'];fmodel=path/c['variance']
        self.enc=runtime.InferenceSession(str(fenc),opt,providers=['CPUExecutionProvider']);self.model=runtime.InferenceSession(str(fmodel),opt,providers=['CPUExecutionProvider'])
        assert {o.name for o in self.model.get_outputs()}=={k+'_pred' for k in self.names}
        self.embed=None;files=[path/'dsconfig.yaml',ph,fenc,fmodel]+([langfile] if langfile else [])
        if 'spk_embed' in {i.name for i in self.model.get_inputs()}:
            matches=[x for x in c['speakers'] if x==speaker or x.split('/')[-1]==speaker.split('/')[-1]]
            if not matches and len(c['speakers'])==1:matches=c['speakers']
            assert len(matches)==1,(speaker,c['speakers']);self.speaker=matches[0]
            emb=path/(self.speaker+'.emb');files.append(emb)
            self.embed=np.fromfile(emb,np.float32);assert self.embed.size==c['hidden_size']
        else:self.speaker='model_default'
        self.files={str(p.relative_to(base) if p.is_relative_to(base) else p.name):hashlib.file_digest(p.open('rb'),'sha256').hexdigest() for p in files}
    @staticmethod
    def run(session,d):
        req={i.name for i in session.get_inputs()};assert req<=d.keys(),req-d.keys()
        return dict(zip([x.name for x in session.get_outputs()],session.run(None,{k:d[k] for k in req})))
    def synth(self,phones,durations,f0,steps=20):
        if not self.names:return {},{'variance_predictor_calls':0,'variance_reason':'acoustic graph has no variance inputs'}
        tokens=[p if p in self.ph else 'en/'+p for p in phones];assert all(p in self.ph for p in tokens),set(tokens)-self.ph.keys()
        pd=np.array([durations],np.int64);n=sum(durations);f0=np.asarray(f0).reshape(-1);assert len(f0)==n
        e=self.run(self.enc,{'tokens':np.array([[self.ph[p] for p in tokens]],np.int64),'languages':np.array([[self.lang.get('en',0) if p!='SP' else 0 for p in tokens]],np.int64),'ph_dur':pd})
        grid=np.arange(n);valid=f0>0;assert valid.any()
        pitch=np.interp(grid,grid[valid],69+12*np.log2(f0[valid]/440)).astype(np.float32).reshape(1,-1)
        ctrl={k:np.zeros((1,n),np.float32) for k in self.names}
        d={**e,'ph_dur':pd,'pitch':pitch,**ctrl,'retake':np.ones((1,n,len(self.names)),bool),'steps':np.array(steps,np.int64)}
        if self.embed is not None:d['spk_embed']=np.tile(self.embed,(1,n,1))
        v=self.run(self.model,d)
        controls={k:v[k+'_pred'].reshape(1,-1) for k in self.names}
        assert all(x.shape==(1,n) and np.isfinite(x).all() for x in controls.values())
        return controls,{'variance_predictor_calls':1,'variance_speaker':self.speaker,'variance_parameters':self.names,'variance_medians':{k:float(np.median(x)) for k,x in controls.items()}}
