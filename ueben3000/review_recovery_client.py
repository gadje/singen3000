"""Owner-authorized recovery transport, explicit local/synthetic mode only."""
import base64,json,urllib.parse,urllib.request,urllib.error
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from pipeline import require,ishash
from review_client import NoRedirect
from hosted_services import verified_recovery
from review_exchange import MAX,encode,decrypt,verify_evidence
from review_recovery import sha,fingerprint,verify_authorization,MAX_VERSION

class RecoveryRelay:
    def __init__(self,origin,token,*,local_test=False,hosted_scope=None):
        u=urllib.parse.urlsplit(origin)
        if local_test is True:
            require(hosted_scope is None and u.scheme=='http' and u.hostname in ('localhost','127.0.0.1') and
                    bool(u.port) and not u.username and not u.password and not u.query and not u.fragment and u.path in ('','/') and ishash(token),
                    'Recovery client requires explicit isolated fixture origin and role')
            self.hosted_scope=None
        else:self.hosted_scope=verified_recovery(hosted_scope,origin,token)
        self.base=origin.rstrip('/')+'/review-recovery';self.token=token
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(self,action,id,version=None,*,auth=None,raw=None):
        require(action in ('latest','status','evidence','offer') and ishash(id),'Invalid recovery action')
        require((action=='latest' and version is None) or (action!='latest' and type(version) is int and 1<=version<=MAX_VERSION),'Invalid recovery version')
        require((action=='offer')==(raw is not None and auth is not None),'Invalid offer body')
        url=self.base+'?'+urllib.parse.urlencode({'action':action,'id':id,**({'version':version} if version is not None else {})})
        headers={'Authorization':'Bearer '+self.token,'Accept':'application/json','User-Agent':'Ueben3000ReviewRecovery/1.0'}
        if self.hosted_scope:headers['OAI-Sites-Authorization']='Bearer '+self.hosted_scope.platform_token
        if action=='offer':
            if self.hosted_scope:verify_authorization(auth,self.hosted_scope.owner_public_pem,self.hosted_scope.owner_sha,self.hosted_scope.deployment_sha,allow_expired=True)
            require(isinstance(raw,bytes) and 0<len(raw)<=MAX,'Invalid encrypted recovery size')
            headers.update({'Content-Type':'application/json','X-Review-SHA256':sha(raw),'X-Recovery-Authorization':base64.b64encode(encode(auth)).decode()})
        try:
            with self.opener.open(urllib.request.Request(url,data=raw,headers=headers,method='POST' if raw is not None else 'GET'),timeout=45) as r:
                require(r.geturl()==url,'Recovery redirect prohibited');data=r.read(MAX+1);require(len(data)<=MAX,'Recovery response too large')
                if action=='evidence':
                    h=r.headers.get('X-Review-SHA256');a=r.headers.get('X-Recovery-Authorization')
                    require(ishash(h) and sha(data)==h and isinstance(a,str) and len(a)<=4096,'Recovery response differs')
                    parsed=base64.b64decode(a,validate=True);auth=json.loads(parsed)
                    require(encode(auth)==parsed,'Non-canonical recovery receipt')
                    return data,h,auth
        except urllib.error.HTTPError as ex:
            if ex.code==404 and action in ('status','latest'):return None
            raise RuntimeError('Private recovery HTTP '+str(ex.code)) from None
        return json.loads(data)
    def offer(self,auth,raw):
        b=auth['body'];return self.request('offer',b['review_id'],b['version'],auth=auth,raw=raw)

def receive(relay,review_id,replacement_private_pem,owner_public_pem,owner_sha,deployment,*,at=None):
    """Decrypt only the current independently authorized reissue; read-only."""
    scope=getattr(relay,'hosted_scope',None)
    if scope:require(scope.owner_public_pem==owner_public_pem and scope.owner_sha==owner_sha and scope.deployment_sha==deployment,'Private recovery owner/deployment differs')
    receipt=relay.request('latest',review_id)
    require(isinstance(receipt,dict) and set(receipt)=={'id','version','authorization_sha','envelope_sha','original_envelope_sha','recipient_sha','previous_sha'} and receipt['id']==review_id,'No current recovery receipt')
    raw,h,auth=relay.request('evidence',review_id,receipt['version'])
    b,auth_sha=verify_authorization(auth,owner_public_pem,owner_sha,deployment,at=at,allow_expired=True)
    require(receipt=={'id':b['review_id'],'version':b['version'],'authorization_sha':auth_sha,'envelope_sha':h,
                      'original_envelope_sha':b['original_envelope_sha'],'recipient_sha':b['replacement_recipient_sha'],
                      'previous_sha':b['previous_envelope_sha']},'Recovery receipt scope differs')
    key=serialization.load_pem_private_key(replacement_private_pem,password=None)
    require(isinstance(key,rsa.RSAPrivateKey) and fingerprint(key.public_key())==b['replacement_recipient_sha'],'Wrong replacement recipient key')
    packet=decrypt(review_id,'evidence',raw,replacement_private_pem);verify_evidence(review_id,packet)
    require(sha(encode(packet))==b['packet_sha'] and packet['input_sha']==b['input_sha'] and packet['evidence_sha']==b['evidence_sha'],'Reissued plaintext differs from independently authorized scope')
    return packet,receipt
