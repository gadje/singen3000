"""Owner-authorized *key-loss* recovery, isolated until separately provisioned.

The old ciphertext and review identity never change. The private worker can
reissue its already retained exact evidence to a new recipient only after a
detached signature from a separately pinned owner recovery key. Recovery
does not approve a correction, a source, a budget, or any publication.
A compromised key/token is a separate incident requiring actual revocation.
"""
import base64,hashlib,json,time
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import ed25519,rsa
from pipeline import require,ishash,tx
from review_exchange import encode,encrypt,evidence_packet,verify_evidence,MAX

FMT='ueben-review-key-loss-reissue-1'
FIELDS={'format','deployment_sha','review_id','source_sha','input_sha','evidence_sha','packet_sha',
        'original_envelope_sha','previous_envelope_sha','replacement_recipient_sha','version','issued_at','expires_at','nonce'}
MAX_WINDOW=24*3600
MAX_VERSION=16
def sha(data):return hashlib.sha256(data).hexdigest()
def fingerprint(key):return sha(key.public_bytes(serialization.Encoding.DER,serialization.PublicFormat.SubjectPublicKeyInfo))
def owner_key(pem,expected):
    require(isinstance(pem,bytes) and 80<=len(pem)<=512 and ishash(expected),'Invalid pinned owner key')
    key=serialization.load_pem_public_key(pem)
    require(isinstance(key,ed25519.Ed25519PublicKey) and fingerprint(key)==expected,'Owner recovery key differs')
    return key
def replacement_key(pem):
    require(isinstance(pem,bytes) and 128<=len(pem)<=4096,'Invalid replacement public key')
    key=serialization.load_pem_public_key(pem)
    require(isinstance(key,rsa.RSAPublicKey) and 3072<=key.key_size<=4096 and key.public_numbers().e==65537,'Invalid replacement reviewer key')
    return key
def verify_authorization(auth,owner_public_pem,owner_sha,deployment,*,at=None,allow_expired=False):
    require(isinstance(auth,dict) and set(auth)=={'body','signature'},'Invalid recovery authorization')
    b=auth['body'];require(isinstance(b,dict) and set(b)==FIELDS and b['format']==FMT,'Invalid recovery scope')
    require(ishash(deployment) and b['deployment_sha']==deployment and all(ishash(b[x]) for x in FIELDS-{'format','version','issued_at','expires_at'}),'Recovery scope differs')
    require(type(b['version']) is int and 1<=b['version']<=MAX_VERSION and type(b['issued_at']) is int and type(b['expires_at']) is int and 0<=b['issued_at']<b['expires_at']<=b['issued_at']+MAX_WINDOW,'Invalid authorization validity')
    now=int(time.time()) if at is None else at
    require(type(now) is int and b['issued_at']<=now and (allow_expired or now<=b['expires_at']),'Recovery authorization not current')
    require(isinstance(auth['signature'],str) and len(auth['signature'])==88,'Invalid owner signature')
    sig=base64.b64decode(auth['signature'],validate=True);require(len(sig)==64 and base64.b64encode(sig).decode()==auth['signature'],'Invalid owner signature')
    try:owner_key(owner_public_pem,owner_sha).verify(sig,encode(b))
    except InvalidSignature:raise ValueError('Unverified owner authorization') from None
    return b,sha(encode(auth))

def current_scope(p,review_id):
    require(ishash(review_id),'Invalid review identity')
    row=p.db.execute("SELECT * FROM review_outbox WHERE id=?",(review_id,)).fetchone()
    require(row is not None and row['status']=='delivered','Only an existing delivered review can be reissued')
    transfer=p.db.execute("SELECT envelope_sha FROM review_transfer WHERE id=?",(review_id,)).fetchone()
    require(transfer is not None and ishash(transfer[0]),'Original encrypted offer missing')
    original=p.artifact(transfer[0]).read_bytes()
    require(sha(original)==transfer[0],'Original encrypted offer differs')
    packet=evidence_packet(p,review_id);ev,_=verify_evidence(review_id,packet)
    require(ev['job']==row['job'] and ev['stage']==row['stage'] and packet['input_sha']==row['input_sha'],'Exact worker evidence differs')
    job=p.db.execute('SELECT source_sha FROM pipeline_jobs WHERE id=?',(row['job'],)).fetchone()
    require(job is not None and ishash(job[0]),'Source binding missing')
    return {'review_id':review_id,'source_sha':job[0],'input_sha':row['input_sha'],'evidence_sha':row['evidence_sha'],
            'packet_sha':sha(encode(packet)),'original_envelope_sha':transfer[0]},packet

def _schema(p):
    p.db.execute("""CREATE TABLE IF NOT EXISTS review_reissues (review_id TEXT NOT NULL REFERENCES review_outbox(id),
       version INTEGER NOT NULL, authorization_sha TEXT NOT NULL UNIQUE, envelope_sha TEXT NOT NULL,
       recipient_sha TEXT NOT NULL, previous_sha TEXT NOT NULL, receipt_sha TEXT, PRIMARY KEY(review_id,version))""")
    p.db.execute("CREATE TABLE IF NOT EXISTS review_reissue_authorizations (authorization_sha TEXT PRIMARY KEY,review_id TEXT NOT NULL,version INTEGER NOT NULL, FOREIGN KEY(review_id,version) REFERENCES review_reissues(review_id,version))")
def _existing(p,id,version):
    if not p.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_reissues'").fetchone():return None
    return p.db.execute('SELECT * FROM review_reissues WHERE review_id=? AND version=?',(id,version)).fetchone()
def challenge(p,review_id,replacement_public_pem,deployment,*,at=None,lifetime=3600,nonce):
    """Public-only challenge for independently authenticated owner signing."""
    require(ishash(deployment) and ishash(nonce) and type(lifetime) is int and 1<=lifetime<=MAX_WINDOW,'Invalid challenge scope')
    scope,_=current_scope(p,review_id)
    previous=scope['original_envelope_sha'];version=1
    if p.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='review_reissues'").fetchone():
        r=p.db.execute("SELECT * FROM review_reissues WHERE review_id=? ORDER BY version DESC LIMIT 1",(review_id,)).fetchone()
        if r:
            require(ishash(r['receipt_sha']),'Previous reissue is not reconciled')
            previous=r['envelope_sha'];version=r['version']+1
    require(version<=MAX_VERSION,'Recovery version limit')
    now=int(time.time()) if at is None else at
    require(type(now) is int and now>=0,'Invalid challenge time')
    return {'format':FMT,'deployment_sha':deployment,**scope,'previous_envelope_sha':previous,
            'replacement_recipient_sha':fingerprint(replacement_key(replacement_public_pem)),
            'version':version,'issued_at':now,'expires_at':now+lifetime,'nonce':nonce}

def renewal_challenge(p,recovery_relay,review_id,version,deployment,*,at=None,lifetime=3600,nonce):
    """Renew only an expired uncommitted authorization to the same recipient.

    An unavailable or ambiguous remote status is a hold, not permission to
    re-encrypt or replace a committed receipt.
    """
    require(ishash(nonce) and type(lifetime) is int and 1<=lifetime<=MAX_WINDOW,'Invalid renewal scope')
    row=_existing(p,review_id,version);require(row is not None and row['receipt_sha'] is None,'No uncommitted recovery')
    old=json.loads(p.artifact(row['authorization_sha']).read_bytes());b=old['body']
    now=int(time.time()) if at is None else at
    require(type(now) is int and b['expires_at']<now and b['deployment_sha']==deployment,'Authorization has not expired or scope differs')
    scope,_=current_scope(p,review_id);require(all(b[k]==v for k,v in scope.items()),'Retained review differs')
    require(recovery_relay.request('status',review_id,version) is None,'Remote recovery already committed; reconcile')
    return {**b,'issued_at':now,'expires_at':now+lifetime,'nonce':nonce}

def prepare(p,relay,auth,replacement_public_pem,owner_public_pem,owner_sha,deployment,*,at=None,recovery_relay=None):
    """Persist exact new encrypted bytes; no remote mutation or QA state change.

    Caller owns the existing pipeline controller lock. Real credentials must
    be verified against independent owner and deployment configuration.
    A retry may recover the exact prepared object after expiry; a new remote
    offer after expiry is forbidden unless already committed by the relay.
    """
    b,auth_sha=verify_authorization(auth,owner_public_pem,owner_sha,deployment,at=at,allow_expired=True)
    require(fingerprint(replacement_key(replacement_public_pem))==b['replacement_recipient_sha'],'Replacement key differs')
    scope,packet=current_scope(p,b['review_id'])
    require(all(b[k]==v for k,v in scope.items()),'Retained review source/evidence differs')
    r=relay.request('status',b['review_id'])
    require(r=={'id':b['review_id'],'evidence_sha':b['original_envelope_sha'],'correction_sha':None,'state':'pending'},'Original remote review is not pending exact evidence')
    old=_existing(p,b['review_id'],b['version'])
    if old:
        require(old['recipient_sha']==b['replacement_recipient_sha'] and old['previous_sha']==b['previous_envelope_sha'],'Conflicting recovery version')
        raw=p.artifact(old['envelope_sha']).read_bytes();require(sha(raw)==old['envelope_sha'],'Retained reissue differs')
        if old['authorization_sha']==auth_sha:return raw,old['envelope_sha'],auth_sha
        previous=json.loads(p.artifact(old['authorization_sha']).read_bytes())['body']
        instant=int(time.time()) if at is None else at
        immutable=FIELDS-{'issued_at','expires_at','nonce'}
        require(old['receipt_sha'] is None and recovery_relay is not None and all(previous[k]==b[k] for k in immutable)
                and previous['expires_at']<instant and b['issued_at']>previous['expires_at'],'Conflicting recovery version')
        verify_authorization(auth,owner_public_pem,owner_sha,deployment,at=at)
        require(recovery_relay.request('status',b['review_id'],b['version']) is None,'Remote recovery already committed; reconcile')
        _schema(p)
        with tx(p.db):
            require(p.put_artifact(encode(auth))==auth_sha,'Authorization hash differs')
            p.db.execute('INSERT OR IGNORE INTO review_reissue_authorizations VALUES(?,?,?)',(old['authorization_sha'],b['review_id'],b['version']))
            p.db.execute('INSERT INTO review_reissue_authorizations VALUES(?,?,?)',(auth_sha,b['review_id'],b['version']))
            result=p.db.execute('UPDATE review_reissues SET authorization_sha=? WHERE review_id=? AND version=? AND authorization_sha=? AND receipt_sha IS NULL',(auth_sha,b['review_id'],b['version'],old['authorization_sha']))
            require(result.rowcount==1,'Recovery changed during renewal')
        return raw,old['envelope_sha'],auth_sha
    verify_authorization(auth,owner_public_pem,owner_sha,deployment,at=at)
    if b['version']==1:require(b['previous_envelope_sha']==b['original_envelope_sha'],'Original parent differs')
    else:
        prev=_existing(p,b['review_id'],b['version']-1)
        require(prev is not None and prev['envelope_sha']==b['previous_envelope_sha'] and ishash(prev['receipt_sha']),'Previous recovery not reconciled')
    _schema(p)
    with tx(p.db):
        require(_existing(p,b['review_id'],b['version']) is None,'Recovery changed during preparation')
        require(p.put_artifact(encode(auth))==auth_sha,'Authorization hash differs')
        raw=encrypt(b['review_id'],'evidence',packet,replacement_public_pem)
        h=p.put_artifact(raw)
        p.db.execute('INSERT INTO review_reissues VALUES(?,?,?,?,?,?,NULL)',
                     (b['review_id'],b['version'],auth_sha,h,b['replacement_recipient_sha'],b['previous_envelope_sha']))
        p.db.execute('INSERT INTO review_reissue_authorizations VALUES(?,?,?)',(auth_sha,b['review_id'],b['version']))
    return raw,h,auth_sha

def acknowledge(p,auth,receipt):
    """Record exact immutable relay receipt, never resolve the underlying review."""
    b=auth['body'];row=_existing(p,b['review_id'],b['version'])
    a_sha=sha(encode(auth))
    require(row is not None,'No exact prepared recovery')
    known=(a_sha==row['authorization_sha'] or p.db.execute('SELECT 1 FROM review_reissue_authorizations WHERE authorization_sha=? AND review_id=? AND version=?',(a_sha,b['review_id'],b['version'])).fetchone() is not None)
    require(known,'No exact prepared authorization')
    expected={'id':b['review_id'],'version':b['version'],'authorization_sha':a_sha,
              'envelope_sha':row['envelope_sha'],'original_envelope_sha':b['original_envelope_sha'],
              'recipient_sha':row['recipient_sha'],'previous_sha':row['previous_sha']}
    require(receipt==expected,'Recovery relay receipt differs')
    h=p.put_artifact(encode(receipt))
    with tx(p.db):
        require(row['receipt_sha'] in (None,h),'Conflicting recovery receipt')
        p.db.execute('UPDATE review_reissues SET receipt_sha=?,authorization_sha=? WHERE review_id=? AND version=?',(h,a_sha,b['review_id'],b['version']))
    return h
