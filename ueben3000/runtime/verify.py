import os,sys,json,hashlib,subprocess,fcntl
from pathlib import Path
os.umask(0o077)
os.chdir(Path(__file__).resolve().parent)
if not __debug__: raise RuntimeError("Run without optimisation")
lock=open('queue.lock','a')
fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
def sha(path):
 with open(path,'rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
assert sha('runtime-manifest.json')=='a74f2ba621430d11eeb130270503f6f931e029374c68d6ae1732efdb161204b6'
assert sha('preferences.json')=='76b5e55d9a94951fb02b67d7ae6bbb598466375397d99bec816e0660f6202c47'
m=json.load(open('runtime-manifest.json'))
p=json.load(open('preferences.json'))
expected={k[0].upper()+('' if i=='default' else i):v for k,d in p['voices'].items() for i,v in d.items()}
assert expected==m['assignments']
files={'renderer.py':m['renderer_sha256'],**m['configuration_sha256']}
for voice in m['voices']:files.update(voice['sha256'])
bad=[f for f,h in files.items() if not Path(f).is_file() or sha(f)!=h]
if bad: raise ValueError(bad)
print(len(files),'fingerprints matched',flush=True)
Path('tests').mkdir(exist_ok=True)
rows=[]
for v in m['voices']:
 cp=subprocess.run([sys.executable,'-I','renderer.py',v['voice']],check=True,capture_output=False,stdout=subprocess.PIPE,text=True,pass_fds=(lock.fileno(),))
 r=json.loads(cp.stdout)
 for k in ['voice','speaker','version','phonemes','sample_rate','expected_hz','samples','sha256']:assert r[k]==v[k],k
 assert r['speaker'].split('/')[-1]==p['models'][r['voice']]['speaker']
 assert sha('tests/'+r['voice'].replace(' ','-')+'.wav')==r['wav_sha256']
 print(r['voice'],r['measured_hz'],flush=True)
 rows.append(r)
assert len(set(x['wav_sha256'] for x in rows))==5
tmp=Path('tests/verified.tmp')
tmp.write_text(json.dumps(dict(voices=rows,assignments=expected),indent=2))
tmp.replace('tests/verified.json')
