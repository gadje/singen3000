"""Private DiffSinger acoustic+vocoder renderer; inputs are verified phonemes and frame-level f0."""
from pathlib import Path
import hashlib, json, os, gc
# Fail closed: this local inference worker has no reason to create sockets or
# connect to external services. This also protects against library telemetry.
import ctypes, errno

def deny_network():
 lib=ctypes.CDLL('libseccomp.so.2',use_errno=True)
 lib.seccomp_init.argtypes=[ctypes.c_uint32];lib.seccomp_init.restype=ctypes.c_void_p
 lib.seccomp_syscall_resolve_name.argtypes=[ctypes.c_char_p];lib.seccomp_syscall_resolve_name.restype=ctypes.c_int
 lib.seccomp_rule_add.argtypes=[ctypes.c_void_p,ctypes.c_uint32,ctypes.c_int,ctypes.c_uint];lib.seccomp_rule_add.restype=ctypes.c_int
 lib.seccomp_load.argtypes=[ctypes.c_void_p];lib.seccomp_load.restype=ctypes.c_int
 lib.seccomp_release.argtypes=[ctypes.c_void_p]
 ctx=lib.seccomp_init(0x7fff0000);assert ctx
 try:
  for name in ('socket','socketpair','connect','sendto','sendmsg','sendmmsg','io_uring_setup'):
   nr=lib.seccomp_syscall_resolve_name(name.encode());assert nr>=0 and lib.seccomp_rule_add(ctx,0x00050000|errno.EPERM,nr,0)==0,name
  assert lib.seccomp_load(ctx)==0,'Network confinement failed'
 finally:lib.seccomp_release(ctx)
 import socket
 try: socket.socket(socket.AF_INET,socket.SOCK_STREAM)
 except PermissionError: pass
 else: raise RuntimeError('Network confinement self-test failed')

deny_network()
import numpy as np
import onnxruntime as rt
rt.disable_telemetry_events()
import yaml
from scipy.io.wavfile import write
from scipy.signal import correlate
ROOT=Path(__file__).resolve().parent
MODELS=ROOT/'models'
SHI=next(MODELS.glob('Shisakune-Demo*'))
KII=next(MODELS.glob('kiiro/*/Configs'))
ALEX=MODELS/'Alex_Floarea_DS'
TIGER=MODELS/'tiger'
VOICES={
 'Shisakune Symphonic':(SHI,'symphonic','4.5.1'),
 'Shisakune Smooth':(SHI,'smooth','4.5.1'),
 'TIGER Disco':(TIGER,'tiger_disco','v106'),
 'Kiiro Soft':(KII,'embeds/KiiroSoft','1.31'),
 'Alex Floarea Awaken':(ALEX,'embeds/Awaken','WAVE 7'),
}
ASSIGNMENTS={'S':'Shisakune Symphonic','S1':'Shisakune Symphonic','S2':'Shisakune Smooth','A':'Shisakune Smooth','A1':'Shisakune Symphonic','A2':'TIGER Disco','T':'Kiiro Soft','T1':'Kiiro Soft','T2':'Alex Floarea Awaken','B':'Alex Floarea Awaken','B1':'Kiiro Soft','B2':'Alex Floarea Awaken'}
def sha(p):
 with open(p,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
class Voice:
 def __init__(self,name):
  base,speaker,version=VOICES[name];self.name=name;self.version=version;self.speaker=speaker
  if base==TIGER:
   cfg=yaml.safe_load((base/'dsacoustic/dsconfig.yaml').read_text()); ac=base/'dsacoustic/acoustic.onnx';ph=base/'dsacoustic/phonemes.txt';em=base/'dsacoustic'/f'{speaker}.emb';langs={};voc=base/'dsvocoder/tgm_hifigan.onnx'
   assert any(s.endswith('.'+speaker) for s in cfg['speakers'])
  else:
   cfg=yaml.safe_load((base/'dsconfig.yaml').read_text(encoding='utf-8-sig'));assert speaker in cfg['speakers'];ac=base/cfg['acoustic'];ph=base/cfg['phonemes'];em=base/(speaker+'.emb');langs=json.loads((base/cfg['languages']).read_text()) if cfg.get('use_lang_id') else {};vc=yaml.safe_load((base/'dsvocoder/vocoder.yaml').read_text());voc=base/'dsvocoder'/vc['model'];assert vc['sample_rate']==cfg['sample_rate'] and vc['hop_size']==cfg['hop_size'] and vc['num_mel_bins']==cfg['num_mel_bins']
  self.cfg=cfg;self.langs=langs;self.ph=json.loads(ph.read_text()) if ph.suffix=='.json' else {p:i for i,p in enumerate(ph.read_text().splitlines())};self.embed=np.fromfile(em,np.float32);assert len(self.embed)==cfg['hidden_size']; self.files=[ac,ph,em,voc];self.sr=cfg['sample_rate'];self.hop=cfg['hop_size']
  o=rt.SessionOptions();o.intra_op_num_threads=4;o.inter_op_num_threads=1;o.log_severity_level=3;o.graph_optimization_level=rt.GraphOptimizationLevel.ORT_ENABLE_BASIC
  self.ac=rt.InferenceSession(str(ac),o,providers=['CPUExecutionProvider']);self.vo=rt.InferenceSession(str(voc),o,providers=['CPUExecutionProvider'])
 def synth(self,phones,durations,f0,language_ids=None,steps=12,controls=None):
  assert all(p in self.ph for p in phones),set(phones)-self.ph.keys(); assert len(phones)==len(durations) and all(x>0 for x in durations)
  f=np.asarray(f0,dtype=np.float32).reshape(1,-1);n=f.shape[-1];assert n==sum(durations) and np.isfinite(f).all() and (f>=0).all()
  z=np.zeros_like(f);feeds={'tokens':np.array([[self.ph[p] for p in phones]],np.int64),'durations':np.array([durations],np.int64),'f0':f,'spk_embed':np.tile(self.embed,(1,n,1)),'steps':np.array(steps,np.int64),'depth':np.array(self.cfg.get('max_depth',.6),np.float32),'gender':z,'velocity':np.ones_like(z),'tension':z,'breathiness':z,'voicing':z}
  if self.langs:
   if language_ids is None:raise ValueError('Explicit per-token language IDs required')
   assert len(language_ids)==len(phones) and all(i==0 or i in self.langs.values() for i in language_ids);feeds['languages']=np.array([language_ids],np.int64)
  for k,v in (controls or {}).items():
   assert k in {'gender','velocity','tension','breathiness','voicing'};feeds[k]=np.broadcast_to(np.asarray(v,np.float32),f.shape).copy()
  names={i.name for i in self.ac.get_inputs()}; assert names<=feeds.keys(), names-feeds.keys();mel=self.ac.run(None,{k:feeds[k] for k in names})[0];assert mel.shape==(1,n,self.cfg['num_mel_bins']) and np.isfinite(mel).all()
  y=self.vo.run(None,{'mel':mel,'f0':f})[0].squeeze();assert y.shape==(n*self.hop,) and np.isfinite(y).all();return y

def test(name):
 v=Voice(name); hi=name.startswith('Shisakune') or name=='TIGER Disco'; pitches=[293.665,329.628] if hi else [146.832,164.814];dur=[18,7,78,7,78,18];n=sum(dur);f=np.zeros(n,np.float32);f[18:103]=pitches[0];f[103:188]=pitches[1];p=['SP','l','aa','l','aa','SP'];p=[x if x=='SP' or x in v.ph else 'en/'+x for x in p];lang=[0]+[v.langs.get('en',0)]*4+[0];y=v.synth(p,dur,f,lang); peak=float(np.max(np.abs(y)));assert .005<peak<5,peak
 measured=[];rms=[]
 for start,expected in [(40,pitches[0]),(125,pitches[1])]:
  s=y[start*v.hop:(start+35)*v.hop];rms.append(float(np.sqrt(np.mean(s*s))));s=s-s.mean();ac=correlate(s,s,method='fft')[len(s)-1:];lo=round(v.sr/expected*.78);hi=round(v.sr/expected*1.25);lag=int(np.argmax(ac[lo:hi+1]))+lo;hz=v.sr/lag; cents=1200*np.log2(hz/expected);assert abs(cents)<80,(name,expected,hz,cents);assert rms[-1]>.001 and ac[lag]/ac[0]>.25,(name,rms[-1],float(ac[lag]/ac[0]));measured.append(round(hz,2))
 out=ROOT/'tests'/(name.replace(' ','-')+'.wav');write(out,v.sr,(np.clip(y,-1,1)*32767).astype(np.int16));return {'voice':name,'speaker':v.speaker,'version':v.version,'phonemes':p,'sample_rate':v.sr,'samples':len(y),'expected_hz':pitches,'measured_hz':measured,'peak':peak,'note_rms':rms,'sha256':{str(x.relative_to(ROOT)):sha(x) for x in v.files},'wav_sha256':sha(out)}
if __name__=='__main__':
 import sys
 if len(sys.argv)>1: print(json.dumps(test(sys.argv[1]),ensure_ascii=False),flush=True)
 else:
  import subprocess
  rows=[]
  for name in VOICES:
   cp=subprocess.run([sys.executable,__file__,name],capture_output=True,text=True); print(cp.stdout,flush=True);assert cp.returncode==0,cp.stderr;rows.append(json.loads(cp.stdout))
  for i,a in enumerate(rows):
   assert all(a['wav_sha256']!=b['wav_sha256'] for b in rows[:i])
  tmp=ROOT/'tests/verified.tmp';tmp.write_text(json.dumps({'voices':rows,'assignments':ASSIGNMENTS},indent=2,ensure_ascii=False));tmp.replace(ROOT/'tests/verified.json')
