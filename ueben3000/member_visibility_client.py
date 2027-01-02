"""Explicit synthetic-local member approval transport and exact readback.

No real activation. A production controller must separately configure verified
scoped role, actual origins and cutover authority. The proof builder validates
the immutable upstream ledger; the endpoint independently checks exact package
and performs an atomic expected-member-proof CAS.
"""
import base64,hashlib,json,time,urllib.parse,urllib.request,urllib.error
from pipeline import require,ishash,digest,tx
from member_visibility import build_proof
from hosted_services import verified_member
from pipeline_intake import encoded
from pipeline_notation import dependency
from review_client import NoRedirect
MAX=244*1024*1024
SLOT={'source','package','rights_sha','proof_sha','generation','enabled'}
def sha(b):return hashlib.sha256(b).hexdigest()
def valid_slot(row,source):
    require(isinstance(row,dict) and set(row)==SLOT and row['source']==source and all(ishash(row[k]) for k in ('source','package','rights_sha','proof_sha')) and type(row['generation']) is int and row['generation']>=0 and type(row['enabled']) is bool,'Invalid member slot receipt')
    return row
def exact_local(value):
    u=urllib.parse.urlsplit(value);require(u.scheme=='http' and u.hostname in ('localhost','127.0.0.1') and bool(u.port) and not u.username and not u.password and not u.query and not u.fragment and u.path in ('','/'),'Expected isolated local service origin')
    return value.rstrip('/')
class VisibilityClient:
    def __init__(self,origin,secret,*,local_test=False,hosted_scope=None):
        require(ishash(secret),'Missing member approval role')
        self.local_test=local_test is True
        if self.local_test:
            require(hosted_scope is None,'Do not mix fixture and hosted scopes');self.origin=exact_local(origin);self.hosted_scope=None
        else:
            self.hosted_scope=verified_member(hosted_scope,origin,'member_approval',secret);self.origin=self.hosted_scope.backend
        self.secret=secret;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def _request(self,action,*,source=None,body=None):
        require(action in ('status','approve','rollback','withdraw'),'Invalid member visibility action')
        url=self.origin+'/member-visibility?'+urllib.parse.urlencode({'action':action,**({'source':source} if source is not None else {})})
        headers={'Authorization':'Bearer '+self.secret,'Accept':'application/json','User-Agent':'Ueben3000MemberVisibility/1.0'}
        if body is not None:headers['Content-Type']='application/json'
        try:
            with self.opener.open(urllib.request.Request(url,data=json.dumps(body,sort_keys=True,separators=(',',':')).encode() if body is not None else None,headers=headers,method='POST' if body is not None else 'GET'),timeout=90) as r:
                require(r.geturl()==url,'Member visibility redirect prohibited');raw=r.read(16385);require(len(raw)<=16384,'Oversized member visibility receipt');return json.loads(raw)
        except urllib.error.HTTPError as ex:
            if ex.code==404 and action=='status':return None
            raise RuntimeError('Member visibility HTTP '+str(ex.code)) from None
    def status(self,source):
        require(ishash(source),'Invalid member source');r=self._request('status',source=source)
        return None if r is None else valid_slot(r,source)
    def approve(self,proof):
        h=digest(proof);r=self._request('approve',body=proof)
        require(isinstance(r,dict) and set(r)==SLOT|{'ok','state','operation_sha'} and r['ok'] is True and r['state']=='approved' and r['operation_sha']==h,'Member approval receipt differs')
        result=valid_slot({k:r[k] for k in SLOT},proof['source'])
        require(result['package']==proof['package'] and result['rights_sha']==proof['rights_sha'] and result['proof_sha']==h and result['enabled'],'Member approved slot differs')
        return result
    def reconcile(self,proof):
        """Read-only adoption after unknown response; never invent another proof."""
        r=self.status(proof['source'])
        if r and r['proof_sha']==digest(proof):
            require(r['package']==proof['package'] and r['rights_sha']==proof['rights_sha'] and r['enabled'],'Exact recovered member slot differs')
            return r
        require((r is None and proof['previous_proof'] is None) or (r and r['proof_sha']==proof['previous_proof'] and r['enabled']),'Conflicting member revision; hold')
        return None

    def restore(self,active,previous,failure_sha):
        require(ishash(failure_sha) and active['source']==previous['source'] and active['proof_sha']!=previous['proof_sha'],'Invalid rollback scope')
        current=self.status(active['source']);require(current is not None,'Member slot missing')
        if all(current[k]==previous[k] for k in ('source','package','rights_sha','proof_sha','enabled')):
            require(current['enabled'] and current['generation']>active['generation'],'Stale rollback state');return current
        require(current==active,'Conflicting member revision; hold')
        body={'format':'ueben-member-visibility-rollback-1','source':active['source'],'active_proof':active['proof_sha'],'previous_proof':previous['proof_sha'],'failed_readback_sha':failure_sha,'origin':self.origin}
        r=self._request('rollback',body=body)
        require(isinstance(r,dict) and set(r)==SLOT|{'ok','state','operation_sha'} and r['ok'] is True and r['state']=='rolled_back' and r['operation_sha']==digest(body),'Rollback receipt differs')
        result=valid_slot({k:r[k] for k in SLOT},active['source'])
        require(all(result[k]==previous[k] for k in ('source','package','rights_sha','proof_sha','enabled')) and result['generation']>active['generation'],'Restored member slot differs')
        return result
    def suspend(self,active,failure_sha):
        require(ishash(failure_sha),'Invalid failed readback evidence')
        current=self.status(active['source']);require(current is not None,'Member slot missing')
        if not current['enabled']:
            require(all(current[k]==active[k] for k in ('source','package','rights_sha','proof_sha')) and current['generation']>active['generation'],'Conflicting suspension');return current
        require(current==active,'Conflicting member revision; hold')
        body={'format':'ueben-member-visibility-withdrawal-1','source':active['source'],'active_proof':active['proof_sha'],'revocation_sha':failure_sha,'origin':self.origin}
        r=self._request('withdraw',body=body)
        require(isinstance(r,dict) and set(r)==SLOT|{'ok','state','operation_sha'} and r['ok'] is True and r['state']=='withdrawn' and r['operation_sha']==digest(body),'Withdrawal receipt differs')
        result=valid_slot({k:r[k] for k in SLOT},active['source'])
        require(not result['enabled'] and all(result[k]==active[k] for k in ('source','package','rights_sha','proof_sha')) and result['generation']>active['generation'],'Suspended member slot differs')
        return result

def plan(p,job,client):
    source=p.db.execute('SELECT source_sha FROM pipeline_jobs WHERE id=?',(job,)).fetchone()
    require(source is not None,'Missing exact job')
    previous=client.status(source[0])
    require(previous is None or previous['enabled'],'Previously withdrawn member source requires independent recovery')
    return build_proof(p,job,client.origin,previous['proof_sha'] if previous else None,local_test=getattr(client,'local_test',True)),previous

class MemberReadback:
    """Bounded actual synthetic member readback with separate listen role."""
    def __init__(self,backend,frontend,listen=None,*,local_test=False,hosted_scope=None):
        self.local_test=local_test is True
        if self.local_test:
            require(hosted_scope is None and ishash(listen),'Explicit isolated member listen role required')
            self.back=exact_local(backend);self.front=exact_local(frontend);self.listen=listen;self.hosted_scope=None
        else:
            require(listen is None and hosted_scope is not None,'Hosted readback requires separate scoped machine role, not a member password')
            self.hosted_scope=verified_member(hosted_scope,backend,'member_readback',hosted_scope.token('member_readback'))
            self.back=self.hosted_scope.backend;self.front=self.hosted_scope.frontend;require(frontend==self.front,'Hosted frontend origin differs');self.listen=None
        require(self.back!=self.front,'Separate origins required')
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def mint(self,slot):
        require(not self.local_test and self.listen is None and slot['enabled'] is True,'Readback mint requires exact approved slot')
        scope={k:slot[k] for k in ('source','package','proof_sha')};url=self.back+'/worker-member-readback'
        hdr={'Authorization':'Bearer '+self.hosted_scope.token('member_readback'),'Accept':'application/json','Content-Type':'application/json','User-Agent':'Ueben3000MemberReadback/1.0'}
        try:
            with self.opener.open(urllib.request.Request(url,data=encoded(scope),headers=hdr,method='POST'),timeout=45) as r:
                require(r.geturl()==url and r.status==201,'Readback capability receipt differs');raw=r.read(16385);require(len(raw)<=16384,'Readback receipt too large')
        except urllib.error.HTTPError as ex:raise RuntimeError('Member readback mint HTTP '+str(ex.code)) from None
        v=json.loads(raw);now=int(time.time()*1000)
        require(set(v)==set(scope)|{'listen','expiresAt'} and all(v[k]==scope[k] for k in scope) and ishash(v['listen']) and type(v['expiresAt']) is int and now<v['expiresAt']<=now+120000,'Invalid exact short-lived readback scope')
        self.listen=v['listen']
    def revoke(self):
        token=self.listen;self.listen=None
        if self.local_test or not token:return
        url=self.back+'/v1/logout';hdr={'Origin':self.front,'Authorization':'Bearer '+token,'Accept':'application/json','User-Agent':'Ueben3000MemberReadback/1.0'}
        try:
            with self.opener.open(urllib.request.Request(url,headers=hdr,method='POST'),timeout=30) as r:
                require(r.geturl()==url and r.status==204,'Readback revoke receipt differs')
        except (urllib.error.URLError,RuntimeError,ValueError):
            # Scoped token expires within two minutes even if acknowledgement is lost.
            pass
    def read(self,source,with_role):
        require(ishash(source),'Invalid source scope');url=self.back+'/v1/piece?'+urllib.parse.urlencode({'id':source})
        hdr={'Origin':self.front,'Accept':'application/json','User-Agent':'Ueben3000MemberReadback/1.0'}
        if with_role:
            require(ishash(self.listen),'No exact readback capability');hdr['Authorization']='Bearer '+self.listen
        try:
            with self.opener.open(urllib.request.Request(url,headers=hdr),timeout=120) as r:
                require(r.geturl()==url and r.headers.get('Cache-Control')=='private, no-store' and r.headers.get('Access-Control-Allow-Origin')==self.front,'Private member response scope differs')
                raw=r.read(MAX+1);require(len(raw)<=MAX,'Oversized member readback');return json.loads(raw)
        except urllib.error.HTTPError as e:raise RuntimeError('Member visibility readback HTTP '+str(e.code)) from None
    def verify(self,p,job,slot):
        pkg=dependency(p,job,'package');require(pkg['source_sha']==slot['source'] and pkg['assets']['manifest.json']==slot['package'] and slot['enabled'],'Verification slot differs')
        manifest=json.loads(p.artifact(slot['package']).read_text())
        try:self.read(slot['source'],False)
        except RuntimeError as e:require(str(e).endswith('HTTP 401'),'Unexpected denied member access')
        else:raise ValueError('Private member gate failed')
        if not self.local_test:self.mint(slot)
        try:
            actual=self.read(slot['source'],True);audio=actual.pop('audio',None)
            require(actual==manifest['metadata'] and isinstance(audio,list) and len(audio)==len(manifest['audio']),'Member-visible metadata/stem count differs')
            for d,b64 in zip(manifest['audio'],audio,strict=True):
                raw=base64.b64decode(b64,validate=True);require(len(raw)==d['bytes'] and sha(raw)==d['sha256'],'Member-visible stem differs')
            return {'format':'ueben-member-visibility-readback-1','origin':self.back,'source':slot['source'],'package':slot['package'],'proof_sha':slot['proof_sha'],'audio':manifest['audio'],'private_access':True}
        finally:
            if not self.local_test:self.revoke()


def _schema(p):
    p.db.execute("""CREATE TABLE IF NOT EXISTS member_visibility_intents(
        job TEXT PRIMARY KEY REFERENCES pipeline_jobs(id), plan_sha TEXT NOT NULL,
        state TEXT NOT NULL CHECK(state IN ('prepared','approved','verified','failure','rolled_back','suspended')),
        active_sha TEXT, failure_sha TEXT, result_sha TEXT)""")
def _row(p,job):return p.db.execute('SELECT * FROM member_visibility_intents WHERE job=?',(job,)).fetchone()
def _change(p,job,old,new,column,artifact):
    require(column in ('active_sha','failure_sha','result_sha'),'Unexpected member state field')
    with tx(p.db):
        result=p.db.execute('UPDATE member_visibility_intents SET state=?, '+column+'=? WHERE job=? AND state=?',(new,artifact,job,old))
        require(result.rowcount==1,'Member state changed; reconcile first')
def advance(p,job,client,reader):
    """One resumable synthetic member-visibility pass.

    Caller holds the same exclusive pipeline controller lock. A lost approval
    or rollback response is reconciled against the exact durable proof and
    previous snapshot. No new publication or source permission is created.
    """
    require(client.origin==reader.back,'Exact member service required')
    if getattr(client,'local_test',True):require(exact_local(client.origin)==client.origin and getattr(reader,'local_test',True),'Exact isolated member service required')
    else:require(not reader.local_test and reader.hosted_scope is client.hosted_scope and client.hosted_scope.backend==client.origin,'Independent verified hosted role scope required')
    _schema(p);r=_row(p,job)
    if r is None:
        proof,previous=plan(p,job,client);intent={'format':'ueben-member-visibility-intent-1','proof':proof,'previous':previous}
        h=p.put_artifact(encoded(intent))
        with tx(p.db):p.db.execute("INSERT INTO member_visibility_intents VALUES(?,?,'prepared',NULL,NULL,NULL)",(job,h))
        r=_row(p,job)
    intent=json.loads(p.artifact(r['plan_sha']).read_text());require(intent['format']=='ueben-member-visibility-intent-1','Invalid durable member plan')
    proof=intent['proof'];previous=intent['previous']
    require(build_proof(p,job,client.origin,previous['proof_sha'] if previous else None,local_test=getattr(client,'local_test',True))==proof,'Exact prior verification changed')
    if r['state'] in ('verified','rolled_back','suspended'):return dict(r)
    if r['state']=='prepared':
        active=client.reconcile(proof)
        if active is None:active=client.approve(proof)
        h=p.put_artifact(encoded(active));_change(p,job,'prepared','approved','active_sha',h);r=_row(p,job)
    active=valid_slot(json.loads(p.artifact(r['active_sha']).read_text()),proof['source'])
    require(active['proof_sha']==digest(proof) and active['package']==proof['package'] and active['rights_sha']==proof['rights_sha'] and active['enabled'],'Prepared member approval differs')
    if r['state']=='approved':
        require(client.reconcile(proof)==active,'Approved member revision changed')
        try:
            receipt=reader.verify(p,job,active)
            manifest=json.loads(p.artifact(active['package']).read_text())
            require(receipt=={'format':'ueben-member-visibility-readback-1','origin':client.origin,'source':active['source'],'package':active['package'],'proof_sha':active['proof_sha'],'audio':manifest['audio'],'private_access':True},'Unverified member readback')
        except (RuntimeError,ValueError,OSError) as exc:
            failure={'format':'ueben-member-readback-failure-1','source':active['source'],'package':active['package'],
                     'proof_sha':active['proof_sha'],'origin':client.origin,'error_type':type(exc).__name__}
            h=p.put_artifact(encoded(failure));_change(p,job,'approved','failure','failure_sha',h);r=_row(p,job)
        else:
            h=p.put_artifact(encoded(receipt));_change(p,job,'approved','verified','result_sha',h);return dict(_row(p,job))
    if r['state']=='failure':
        failure=json.loads(p.artifact(r['failure_sha']).read_text())
        require(failure['proof_sha']==active['proof_sha'] and failure['package']==active['package'],'Failure evidence differs')
        result=client.restore(active,previous,r['failure_sha']) if previous else client.suspend(active,r['failure_sha'])
        h=p.put_artifact(encoded(result));_change(p,job,'failure','rolled_back' if previous else 'suspended','result_sha',h)
    return dict(_row(p,job))
