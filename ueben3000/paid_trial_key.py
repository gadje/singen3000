"""Nonce-bound ephemeral API credential transport, no plaintext machine config."""
import re
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from pipeline import require

def _context(nonce):
    require(isinstance(nonce,str) and re.fullmatch('[a-f0-9]{32}',nonce),'Invalid trial nonce')
    return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=('ueben-paid-trial-1:'+nonce).encode())

def encode_key(key,nonce,pem):
    require(isinstance(key,str) and 20<=len(key)<=256 and key.isascii() and all(33<=ord(c)<=126 for c in key),'Invalid API key')
    pub=serialization.load_pem_public_key(pem);require(isinstance(pub,rsa.RSAPublicKey) and pub.key_size>=3072,'Invalid trial recipient')
    return pub.encrypt(key.encode('ascii'),_context(nonce))

def decode_key(ciphertext,nonce,pem):
    priv=serialization.load_pem_private_key(pem,password=None);require(isinstance(priv,rsa.RSAPrivateKey) and priv.key_size>=3072,'Invalid trial recipient')
    key=priv.decrypt(ciphertext,_context(nonce)).decode('ascii');require(20<=len(key)<=256 and all(33<=ord(c)<=126 for c in key),'Invalid API key')
    return key
