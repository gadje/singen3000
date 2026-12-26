"""Install exact local archives in a fresh private runtime."""
from pathlib import Path
import sys,os,zipfile,hashlib,fcntl,json,shutil,tempfile,subprocess
root=Path(__file__).resolve().parent
src=Path(sys.argv[1]).resolve()
os.chdir(root)
os.umask(0o077)
def sha(f):
 with open(f,'rb') as stream:return hashlib.file_digest(stream,'sha256').hexdigest()
if sha('runtime-manifest.json')!='a74f2ba621430d11eeb130270503f6f931e029374c68d6ae1732efdb161204b6':raise ValueError('manifest mismatch')
banks=json.load(open('runtime-manifest.json'))['runtime_sources']
archives={'shisa.zip':('',banks['Shisakune Demo 4.5.1']['archive_sha256']),'alex.zip':('',banks['Alex Floarea [ETERNAL] DS Wave 7']['archive_sha256']),'kiiro.zip':('kiiro',banks['Hikuine Kiiro 1.31']['archive_sha256']),'TIGER_DS_v106.zip':('tiger','2d02e8151da6f3367c27fcfb53a45ad2b3299c5dbfa66b7ea8240975f8f47afe')}
with open('queue.lock','a') as lock:
 fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
 if Path('models').exists():raise FileExistsError('Use a clean runtime directory')
 with tempfile.TemporaryDirectory(dir=root) as tmp:
  for name,(sub,digest) in archives.items():
   path=src/name
   if sha(path)!=digest:raise ValueError(name)
   with zipfile.ZipFile(path) as z:z.extractall(Path(tmp)/'models'/sub)
  (Path(tmp)/'models').rename('models')
subprocess.run([sys.executable,'-I','verify.py'],check=True)
