"""One-time encrypted migration history transport. No scores or secrets in Git.

The worker generates its own recipient key on the persistent private volume;
only its public key is exported through the authenticated deployment channel.
The Dot's sender and worker's receiver credentials are stable, separate roles.
"""
import argparse,base64,hashlib,json,os,secrets,urllib.request,urllib.parse,urllib.error
from pathlib import Path
from cryptography.hazmat.primitives import hashes,serialization
from cryptography.hazmat.primitives.asymmetric import padding,rsa
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from drive_intake import config,connect,fingerprint,bootstrapped_history,plan,apply
from pipeline import require,ishash
from review_client import NoRedirect
MAX=4*1024*1024;FMT='ueben-history-bootstrap-envelope-1'
def encoded(v):return json.dumps(v,sort_keys=True,separators=(',',':'),ensure_ascii=False).encode()
def sha(b):return hashlib.sha256(b).hexdigest()
def b64(b):return base64.b64encode(b).decode('ascii')
def ub(v):return base64.b64decode(v,validate=True)
def context(ident):
    require(ishash(ident),'Invalid bootstrap identity');return (FMT+':'+ident).encode()
def oaep():return padding.OAEP(mgf=padding.MGF1(hashes.SHA256()),algorithm=hashes.SHA256(),label=None)
def keypair(root):
    root=Path(root);root.mkdir(mode=0o700,parents=True,exist_ok=True);require(not root.is_symlink(),'Invalid private key root');p=root/'history-bootstrap-private.pem'
    if not p.exists():
        key=rsa.generate_private_key(public_exponent=65537,key_size=3072)
        private=key.private_bytes(serialization.Encoding.PEM,serialization.PrivateFormat.PKCS8,serialization.NoEncryption())
        try:
            with os.fdopen(os.open(p,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600),'wb') as f:f.write(private);f.flush();os.fsync(f.fileno())
        except FileExistsError:pass
    require(p.is_file() and not p.is_symlink() and (p.stat().st_mode&0o077)==0,'Unsafe private bootstrap key')
    key=serialization.load_pem_private_key(p.read_bytes(),None);require(isinstance(key,rsa.RSAPrivateKey) and key.key_size>=3072,'Invalid bootstrap key')
    return p,key.public_key().public_bytes(serialization.Encoding.PEM,serialization.PublicFormat.SubjectPublicKeyInfo)
def seal(ident,seed,private_config,public_pem):
    ctx=context(ident);j=config(private_config);seed_raw=encoded(seed)
    require(len(seed_raw)<2*1024*1024,'History too large')
    payload=encoded({'format':'ueben-history-seed-1','config_sha':fingerprint(j),'seed_sha':sha(seed_raw),'seed':seed})
    pub=serialization.load_pem_public_key(public_pem);require(isinstance(pub,rsa.RSAPublicKey) and pub.key_size>=3072,'Invalid bootstrap public key')
    key=AESGCM.generate_key(256);nonce=os.urandom(12)
    raw=encoded({'format':FMT,'id':ident,'wrapped_key':b64(pub.encrypt(key,oaep())),'nonce':b64(nonce),'ciphertext':b64(AESGCM(key).encrypt(nonce,payload,ctx))})
    require(len(raw)<=MAX,'Bootstrap envelope too large');return raw

def unseal(ident,raw,private_config,private_pem):
    ctx=context(ident);require(isinstance(raw,bytes) and 0<len(raw)<=MAX,'Invalid envelope size');v=json.loads(raw)
    require(set(v)=={'format','id','wrapped_key','nonce','ciphertext'} and v['format']==FMT and v['id']==ident,'Bootstrap scope differs')
    key=serialization.load_pem_private_key(private_pem,None);require(isinstance(key,rsa.RSAPrivateKey) and key.key_size>=3072,'Invalid bootstrap private key')
    clear=AESGCM(key.decrypt(ub(v['wrapped_key']),oaep())).decrypt(ub(v['nonce']),ub(v['ciphertext']),ctx)
    p=json.loads(clear);require(set(p)=={'format','config_sha','seed_sha','seed'} and p['format']=='ueben-history-seed-1' and p['config_sha']==fingerprint(config(private_config)) and sha(encoded(p['seed']))==p['seed_sha'],'Bootstrap seed or configuration differs');return p

def import_history(root,ident,raw,private_config,private_pem):
    p=unseal(ident,raw,private_config,private_pem);j=config(private_config);db=connect(Path(root));h=sha(raw)
    try:
        db.execute('CREATE TABLE IF NOT EXISTS drive_bootstrap_receipt (singleton INTEGER PRIMARY KEY CHECK(singleton=1), transfer_id TEXT NOT NULL, envelope_sha TEXT NOT NULL, seed_sha TEXT NOT NULL)')
        # The existing singleton's exact seed/config comparison is the recovery
        # proof if process death occurs after bootstrapped_history commits but
        # before the receipt. An unrelated history can never be re-seeded.
        receipt=db.execute('SELECT transfer_id,envelope_sha,seed_sha FROM drive_bootstrap_receipt WHERE singleton=1').fetchone()
        require(receipt is None or receipt==(ident,h,p['seed_sha']),'Different bootstrap already imported')
        row=db.execute('SELECT config_sha256,history_json FROM drive_bootstrap WHERE singleton=1').fetchone()
        if row is None:bootstrapped_history(db,j,p['seed'])
        else:require(row[0]==p['config_sha'] and sha(encoded(json.loads(row[1])))==p['seed_sha'],'Existing history differs; reconcile rather than reseed')
        with db:
            db.execute('INSERT OR IGNORE INTO drive_bootstrap_receipt VALUES(1,?,?,?)',(ident,h,p['seed_sha']))
            require(db.execute('SELECT transfer_id,envelope_sha,seed_sha FROM drive_bootstrap_receipt WHERE singleton=1').fetchone()==(ident,h,p['seed_sha']),'Concurrent bootstrap receipt conflict')
        return {'id':ident,'envelope_sha':h,'seed_sha':p['seed_sha']}
    finally:db.close()

class BootstrapRelay:
    def __init__(self,origin,secret,*,platform_token=None,local=False):
        u=urllib.parse.urlsplit(origin);require(bool(u.hostname) and not u.username and not u.password and not u.query and not u.fragment and u.path in ('','/') and (u.scheme=='https' or local and u.scheme=='http' and u.hostname in ('localhost','127.0.0.1')),'Invalid bootstrap origin');require(ishash(secret),'Invalid stable bootstrap credential')
        self.base=origin.rstrip('/')+'/history-bootstrap';self.secret=secret;self.platform_token=platform_token;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def call(self,action,ident,raw=None,digest=None):
        context(ident);url=self.base+'?'+urllib.parse.urlencode({'action':action,'id':ident});headers={'User-Agent':'Ueben3000HistoryBootstrap/1.0','Authorization':'Bearer '+self.secret,'Accept':'application/json'}
        if self.platform_token:headers['OAI-Sites-Authorization']='Bearer '+self.platform_token
        if raw is not None:
            require(ishash(digest) and len(raw)<=MAX and (action=='ack' or sha(raw)==digest),'Invalid exact transfer');headers.update({'Content-Type':'application/json','X-Bootstrap-SHA256':digest})
        try:
            with self.opener.open(urllib.request.Request(url,data=raw,headers=headers,method='POST' if raw is not None else 'GET'),timeout=60) as response:
                require(response.geturl()==url,'Bootstrap redirect prohibited');data=response.read(MAX+1);h=response.headers.get('X-Bootstrap-SHA256');require(len(data)<=MAX,'Oversized bootstrap response')
        except urllib.error.HTTPError as ex:raise RuntimeError('History bootstrap HTTP '+str(ex.code)) from None
        if action=='fetch':require(ishash(h) and sha(data)==h,'Envelope corrupted');return data
        v=json.loads(data);require(v.get('id')==ident and ishash(v.get('envelope_sha')),'Bootstrap receipt differs');return v
    def pending(self):
        url=self.base+'?action=pending';headers={'User-Agent':'Ueben3000HistoryBootstrap/1.0','Authorization':'Bearer '+self.secret,'Accept':'application/json'}
        if self.platform_token:headers['OAI-Sites-Authorization']='Bearer '+self.platform_token
        try:
            with self.opener.open(urllib.request.Request(url,headers=headers),timeout=45) as r:
                require(r.geturl()==url,'Bootstrap redirect prohibited');data=r.read(4097);require(len(data)<=4096,'Pending receipt too large')
        except urllib.error.HTTPError as ex:raise RuntimeError('History bootstrap pending HTTP '+str(ex.code)) from None
        result=json.loads(data);offers=result.get('offers');require(isinstance(offers,list) and len(offers)<=2 and all(set(x)=={'id','envelope_sha'} and all(ishash(v) for v in x.values()) for x in offers),'Invalid pending offers');return offers
    def offer(self,ident,raw):
        v=self.call('offer',ident,raw,sha(raw));require(v['envelope_sha']==sha(raw),'Offer differs');return v
    def receive(self,root,ident,private_config,private_pem):
        raw=self.call('fetch',ident);proof=import_history(root,ident,raw,private_config,private_pem)
        receipt=self.call('ack',ident,b'',proof['envelope_sha']);require(receipt['state']=='consumed' and receipt['envelope_sha']==proof['envelope_sha'],'Bootstrap acknowledgement differs');return proof


def receive_pending(root,relay,private_config,private_pem):
    """Resume exact previously imported receipt or accept one authorized offer."""
    db=connect(Path(root))
    try:
        db.execute('CREATE TABLE IF NOT EXISTS drive_bootstrap_receipt (singleton INTEGER PRIMARY KEY CHECK(singleton=1), transfer_id TEXT NOT NULL, envelope_sha TEXT NOT NULL, seed_sha TEXT NOT NULL)')
        row=db.execute('SELECT transfer_id,envelope_sha,seed_sha FROM drive_bootstrap_receipt WHERE singleton=1').fetchone()
    finally:db.close()
    if row:
        state=relay.call('status',row[0]);require(state['envelope_sha']==row[1],'Remote receipt differs from private volume')
        if state['state']=='consumed':return {'id':row[0],'envelope_sha':row[1],'seed_sha':row[2]}
        require(state['state']=='offered','Unexpected history status');return relay.receive(root,row[0],private_config,private_pem)
    offers=relay.pending();require(len(offers)==1,'Expected exactly one authorized history offer; reconcile')
    raw=relay.call('fetch',offers[0]['id']);require(sha(raw)==offers[0]['envelope_sha'],'Pending offer digest changed')
    proof=import_history(root,offers[0]['id'],raw,private_config,private_pem)
    receipt=relay.call('ack',proof['id'],b'',proof['envelope_sha']);require(receipt['state']=='consumed' and receipt['envelope_sha']==proof['envelope_sha'],'Bootstrap acknowledgement differs');return proof
