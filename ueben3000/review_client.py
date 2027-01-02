"""Private authorized relay client. Explicit origin/token, TLS and no redirects.

No network request on import/creation. Production caller provides the
dedicated role token from private secret storage and a verified HTTPS origin.
"""
import hashlib
import json
import urllib.parse
import urllib.request
import urllib.error
from pipeline import require,ishash,digest,tx,now
from review_exchange import MAX,encrypt,decrypt,evidence_packet,apply_correction

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None

class Relay:
    def __init__(self,origin,token,*,local_test=False,platform_token=None):
        u=urllib.parse.urlsplit(origin)
        require(not u.username and not u.password and not u.query and not u.fragment and u.path in ("","/")
                and bool(u.hostname) and (u.scheme=="https" or local_test and u.scheme=="http" and u.hostname in ("127.0.0.1","localhost")),
                "Expected exact verified HTTPS relay origin")
        require(ishash(token),"Missing authorized service token")
        self.base=origin.rstrip("/")+"/review-relay";self.token=token
        self.platform_token=platform_token
        if platform_token is not None:require(isinstance(platform_token,str) and not any(c.isspace() for c in platform_token),"Invalid platform credential")
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(self,action,review_id=None,body=None,digest_header=None):
        if review_id is not None:require(ishash(review_id),"Invalid review identity")
        url=self.base+"?"+urllib.parse.urlencode({"action":action,**({"id":review_id} if review_id else {})})
        headers={"Authorization":"Bearer "+self.token,"User-Agent":"Ueben3000Review/1.0","Accept":"application/json"}
        if self.platform_token:headers["OAI-Sites-Authorization"]="Bearer "+self.platform_token
        if body is not None:
            require(isinstance(body,bytes) and len(body)<=MAX and ishash(digest_header),"Invalid relay upload")
            if action not in ("consume","withdraw"):require(hashlib.sha256(body).hexdigest()==digest_header,"Upload hash differs")
            headers.update({"Content-Type":"application/json","X-Review-SHA256":digest_header})
        try:
            with self.opener.open(urllib.request.Request(url,data=body,headers=headers,method="POST" if body is not None else "GET"),timeout=45) as r:
                require(r.geturl()==url,"Relay redirect prohibited")
                raw=r.read(MAX+1);require(len(raw)<=MAX,"Oversized relay result")
                sha=r.headers.get("X-Review-SHA256")
        except urllib.error.HTTPError as e:
            # Do not log raw response contents or credentials.
            if e.code==404 and action in ("status","correction"):return None
            raise RuntimeError("Review relay HTTP "+str(e.code)) from None
        if action in ("evidence","correction"):
            require(ishash(sha) and hashlib.sha256(raw).hexdigest()==sha,"Relay packet corrupted")
            return raw,sha
        return json.loads(raw)
    def offer(self,review_id,raw):
        h=hashlib.sha256(raw).hexdigest()
        r=self.request("offer",review_id,raw,h)
        require(r["id"]==review_id and r["evidence_sha"]==h,"Offer receipt differs")
        return r
    def correct(self,review_id,raw):
        h=hashlib.sha256(raw).hexdigest()
        r=self.request("correct",review_id,raw,h)
        require(r["id"]==review_id and r["correction_sha"]==h,"Correction receipt differs")
        return r
    def withdraw(self,review_id,sha):
        r=self.request("withdraw",review_id,b"",sha)
        require(r["id"]==review_id and r["state"]=="withdrawn" and r["evidence_sha"]==sha,"Withdrawal receipt differs")
        return r
    def consume(self,review_id,sha):
        r=self.request("consume",review_id,b"",sha)
        require(r["id"]==review_id and r["state"]=="consumed" and r["correction_sha"]==sha,"Consumption receipt differs")
        return r

def exact_offer(p,review_id,dot_public_pem):
    p.db.execute("""CREATE TABLE IF NOT EXISTS review_transfer(
        id TEXT PRIMARY KEY REFERENCES review_outbox(id), envelope_sha TEXT NOT NULL)""")
    # Store randomized encryption bytes once, not a fresh envelope on retry.
    with tx(p.db):
        r=p.db.execute("SELECT envelope_sha FROM review_transfer WHERE id=?",(review_id,)).fetchone()
        if r:return p.artifact(r["envelope_sha"]).read_bytes()
        raw=encrypt(review_id,"evidence",evidence_packet(p,review_id),dot_public_pem)
        h=p.put_artifact(raw)
        p.db.execute("INSERT INTO review_transfer VALUES(?,?)",(review_id,h))
        return raw

def sync_worker(p,relay,dot_public_pem,worker_private_pem,*,limit=10):
    """Call only from an explicitly enabled authenticated worker.

    Reconcile a lost upload/ack on next run, do not reencrypt or reapply a
    different correction. Transport is still not a QA bypass.
    """
    require(type(limit) is int and 1<=limit<=100,"Invalid sync limit")
    p.db.execute("""CREATE TABLE IF NOT EXISTS review_transfer(
        id TEXT PRIMARY KEY REFERENCES review_outbox(id), envelope_sha TEXT NOT NULL)""")
    p.db.execute("""CREATE TABLE IF NOT EXISTS review_consumption(
        id TEXT PRIMARY KEY REFERENCES review_outbox(id), correction_envelope_sha TEXT NOT NULL)""")
    p.db.execute("""CREATE TABLE IF NOT EXISTS review_poll(
        id TEXT PRIMARY KEY REFERENCES review_outbox(id), checked REAL NOT NULL)""")
    rows=p.db.execute("""SELECT r.*,t.envelope_sha,c.id AS consumed FROM review_outbox r
        LEFT JOIN review_transfer t ON t.id=r.id LEFT JOIN review_consumption c ON c.id=r.id
        LEFT JOIN review_poll poll ON poll.id=r.id
        WHERE r.status IN ('pending','delivered') OR (r.status='resolved' AND t.id IS NOT NULL AND c.id IS NULL)
        ORDER BY CASE WHEN r.status='pending' THEN 0 ELSE 1 END,COALESCE(poll.checked,0),r.created,r.id LIMIT ?""",(limit,)).fetchall()
    result={"offered":0,"consumed":0}
    for r in rows:
        ident=r["id"]
        if r["status"]=="pending":
            raw=exact_offer(p,ident,dot_public_pem)
            relay.offer(ident,raw)
            p.acknowledge_review(ident,digest({"id":ident,"sha":hashlib.sha256(raw).hexdigest()}))
            result["offered"]+=1
        status=relay.request("status",ident)
        p.db.execute("""INSERT INTO review_poll VALUES(?,?) ON CONFLICT(id) DO UPDATE SET checked=excluded.checked""",(ident,now()))
        if not status:continue
        if status["state"] in ("pending","withdrawn"):
            if r["status"]=="resolved":
                require(status["evidence_sha"]==r["envelope_sha"],"Withdrawal scope differs")
                relay.withdraw(ident,status["evidence_sha"])
                with tx(p.db):p.db.execute("INSERT OR IGNORE INTO review_consumption VALUES(?,?)",(ident,status["evidence_sha"]))
            continue
        require(status["state"] in ("corrected","consumed"),"Unexpected review state")
        raw,sha=relay.request("correction",ident)
        require(sha==status["correction_sha"],"Correction changed")
        packet=decrypt(ident,"correction",raw,worker_private_pem)
        apply_correction(p,ident,packet)
        relay.consume(ident,sha)
        with tx(p.db):
            p.db.execute("INSERT OR IGNORE INTO review_consumption VALUES(?,?)",(ident,sha))
        result["consumed"]+=1
    return result
