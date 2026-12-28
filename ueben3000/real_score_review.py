"""Private encrypted render-review export, never a publication approval."""
import argparse
import hashlib
import os
import struct
import tempfile
import zipfile
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

MAGIC=b'UEBEN-REVIEW-V1\0'
LIMIT=240*1024*1024

def require(ok,message):
    if not ok: raise ValueError(message)

def oaep():
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=None)

def seal(source,public,dest):
    pub=serialization.load_pem_public_key(public.read_bytes())
    require(isinstance(pub,rsa.RSAPublicKey) and pub.key_size>=3072,'Expected a private reviewer public key')
    require(0<source.stat().st_size<=LIMIT,'Review ZIP size exceeds bound')
    key=AESGCM.generate_key(bit_length=256); nonce=os.urandom(12)
    wrapped=pub.encrypt(key,oaep());header=MAGIC+struct.pack('>H',len(wrapped))+wrapped+nonce
    cipher=AESGCM(key).encrypt(nonce,source.read_bytes(),header)
    with dest.open('xb') as f:f.write(header);f.write(cipher)

def unseal(source,private,dest):
    require(source.stat().st_size<=LIMIT+4096,'Encrypted review exceeds bound')
    data=source.read_bytes();require(data.startswith(MAGIC),'Wrong review format')
    n=struct.unpack_from('>H',data,len(MAGIC))[0];head=len(MAGIC)+2
    require(384<=n<=1024 and len(data)>head+n+28,'Bad wrapped key or length')
    key=serialization.load_pem_private_key(private.read_bytes(),password=None)
    require(isinstance(key,rsa.RSAPrivateKey) and key.key_size>=3072,'Expected matching reviewer key')
    plain=AESGCM(key.decrypt(data[head:head+n],oaep())).decrypt(data[head+n:head+n+12],data[head+n+12:],data[:head+n+12])
    require(0<len(plain)<=LIMIT,'Decoded review exceeds bound')
    with dest.open('xb') as f:f.write(plain)

def export(directory,report,public,dest):
    # Only the report and exact validated stem outputs, not job/score, secrets or logs.
    paths=[directory/'report.json']+[directory/p['file'] for p in report['parts']]
    require(all(p.is_file() and not p.is_symlink() and p.parent==directory for p in paths),'Unsafe review output path')
    with tempfile.TemporaryDirectory(prefix='.review-',dir=dest.parent) as tmp:
        raw=Path(tmp)/'stems.zip'
        with zipfile.ZipFile(raw,'x',compression=zipfile.ZIP_DEFLATED,compresslevel=2) as z:
            for p in paths:z.write(p,p.name)
        seal(raw,public,dest)
    return hashlib.sha256(dest.read_bytes()).hexdigest()

if __name__=='__main__':
    os.umask(0o077)
    parser=argparse.ArgumentParser(description=__doc__);parser.add_argument('mode',choices=('decrypt',));parser.add_argument('input',type=Path);parser.add_argument('key',type=Path);parser.add_argument('output',type=Path);a=parser.parse_args();unseal(a.input,a.key,a.output)
