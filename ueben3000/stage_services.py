"""One stable worker-side staging credential bundle, no mutable queue data.

The owner-private stage service is deliberately distinct from production.
Never include Dot private keys, review payloads, score content, queue IDs,
or Drive file IDs; the existing stable Drive configuration is separate.
"""
import json
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pipeline import require,ishash

ORIGIN='https://ueben3000-publish-staging.stirringjade16.chatgpt.site'
ROLES=('history_receiver','review_worker','preview_write','preview_read')
def parse(raw):
    require(isinstance(raw,str) and 0<len(raw)<16384,'Missing bounded stable stage service configuration')
    cfg=json.loads(raw)
    require(isinstance(cfg,dict) and set(cfg)=={'format','origin','sites_dispatch','dot_review_public_pem',*ROLES}
            and cfg['format']=='ueben-stage-services-1' and cfg['origin']==ORIGIN,'Unexpected stage service scope')
    require(all(ishash(cfg[k]) for k in ROLES) and len({cfg[k] for k in ROLES})==len(ROLES),'Dedicated isolated worker service roles required')
    d=cfg['sites_dispatch'];require(isinstance(d,str) and 0<len(d)<4096 and not any(c.isspace() for c in d),'Invalid platform credential')
    pem=cfg['dot_review_public_pem'];require(isinstance(pem,str) and 128<len(pem)<4096 and pem.startswith('-----BEGIN PUBLIC KEY-----\n'),'Expected public reviewer key only')
    k=serialization.load_pem_public_key(pem.encode());require(isinstance(k,rsa.RSAPublicKey) and k.key_size>=3072,'Expected strong reviewer public key')
    return cfg
