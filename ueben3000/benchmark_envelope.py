"""Encrypt benchmark JSON for a specific offline reviewer before artifact upload.

AES-256-GCM protects contents; RSA-OAEP(SHA-256) transports the per-file key.
The recipient's private key stays outside the repository and runner. The
workflow may publish only this encrypted envelope, never the clear result.
"""
import argparse
import base64
import json
import os
from pathlib import Path
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import padding, rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM

AAD=b"ueben-real-score-benchmark-v1"
def b64(x):return base64.b64encode(x).decode("ascii")
def unb64(x):return base64.b64decode(x,validate=True)
def oaep():
    return padding.OAEP(mgf=padding.MGF1(algorithm=hashes.SHA256()),algorithm=hashes.SHA256(),label=None)
def encrypt(data,pem):
    pub=serialization.load_pem_public_key(pem)
    if not isinstance(pub,rsa.RSAPublicKey) or pub.key_size<3072:
        raise ValueError("Expected RSA recipient key of at least 3072 bits")
    key=AESGCM.generate_key(bit_length=256);nonce=os.urandom(12)
    return {"format":AAD.decode(),"key":b64(pub.encrypt(key,oaep())),
        "nonce":b64(nonce),"ciphertext":b64(AESGCM(key).encrypt(nonce,data,AAD))}
def decrypt(envelope,pem):
    if set(envelope)!={"format","key","nonce","ciphertext"} or envelope["format"]!=AAD.decode():
        raise ValueError("Invalid benchmark envelope")
    priv=serialization.load_pem_private_key(pem,password=None)
    if not isinstance(priv,rsa.RSAPrivateKey) or priv.key_size<3072:
        raise ValueError("Expected matching RSA recipient key")
    key=priv.decrypt(unb64(envelope["key"]),oaep())
    return AESGCM(key).decrypt(unb64(envelope["nonce"]),unb64(envelope["ciphertext"]),AAD)
def cli():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("mode",choices=("encrypt","decrypt"))
    p.add_argument("input",type=Path);p.add_argument("key",type=Path);p.add_argument("out",type=Path)
    a=p.parse_args()
    os.umask(0o077)
    data=a.input.read_bytes()
    if a.mode=="encrypt":
        output=json.dumps(encrypt(data,a.key.read_bytes()),separators=(",",":")).encode()
    else:
        output=decrypt(json.loads(data),a.key.read_bytes())
    with a.out.open("xb") as f:f.write(output)
if __name__=="__main__":cli()
