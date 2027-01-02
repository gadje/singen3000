"""Private exact uploaded-source intake; no publication or paid processing.

This adapter uses a separately provisioned stable machine role, not the choir
password, user session, metadata owner proxy or public file access. Default
is an aggregate read-only plan; real acquisition is explicitly enabled by an
authorized controller using its existing durable lock. Rights remain a
separate exact-source review. No production entry point is enabled here.
"""
import hashlib,json,time,urllib.request,urllib.parse,urllib.error
from pathlib import Path
from pipeline import require,ishash,tx
from pipeline_intake import validate_pdf,admit,encoded,MAX_PDF
from scheduled_intake import available_slots
from review_client import NoRedirect


def receipt(row):
    # Wire canonical field order used by the private JS worker; no key or
    # mutable state in this exact source/filename/size/receipt digest.
    return {k:row[k] for k in ('format','source_sha','filename','bytes','created','origin')}

def receipt_digest(row):return hashlib.sha256(json.dumps(receipt(row),ensure_ascii=False,separators=(',',':')).encode()).hexdigest()

def validate(row):
    require(isinstance(row,dict) and set(row)=={'format','source_sha','filename','bytes','created','origin','receipt_sha','queue_capability'} and row['format']=='ueben-member-upload-receipt-1' and row['origin']=='authenticated-member-upload','Invalid source receipt')
    require(all(ishash(row[k]) for k in ('source_sha','receipt_sha','queue_capability')) and receipt_digest(row)==row['receipt_sha'],'Invalid upload receipt digest/capability')
    name=row['filename'];require(isinstance(name,str) and 5<=len(name)<=200 and name.lower().endswith('.pdf') and not any(ord(c)<32 or c in '/\\' for c in name),'Invalid source filename')
    require(type(row['bytes']) is int and 20<=row['bytes']<=MAX_PDF and type(row['created']) is int and row['created']>=0,'Invalid source metadata')
    return row

class UploadIntake:
    def __init__(self,origin,secret,*,local_test=False,platform_token=None):
        u=urllib.parse.urlsplit(origin);require(bool(u.hostname) and not u.username and not u.password and not u.query and not u.fragment and u.path in ('','/') and (u.scheme=='https' or local_test and u.scheme=='http' and u.hostname in ('localhost','127.0.0.1')),'Invalid dedicated intake origin')
        require(ishash(secret),'Missing private upload intake role');self.origin=origin.rstrip('/');self.base=self.origin+'/worker-upload-intake';self.secret=secret;self.platform_token=platform_token
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def request(self,action,row=None,body=None,limit=262144):
        require(action in ('list','read','ack'),'Unexpected intake action')
        headers={'Authorization':'Bearer '+self.secret,'User-Agent':'Ueben3000UploadIntake/1.0','Accept':'application/json' if action!='read' else 'application/pdf'}
        if self.platform_token:headers['OAI-Sites-Authorization']='Bearer '+self.platform_token
        query={'action':action}
        if row is not None:
            validate(row);query['source']=row['source_sha'];headers['X-Upload-Receipt-SHA256']=row['receipt_sha']
        if body is not None:headers['Content-Type']='application/json'
        url=self.base+'?'+urllib.parse.urlencode(query)
        try:
            with self.opener.open(urllib.request.Request(url,data=body,headers=headers,method='POST' if body is not None else 'GET'),timeout=90) as r:
                require(r.geturl()==url,'Upload intake redirect prohibited');data=r.read(limit+1);require(len(data)<=limit,'Oversized upload intake result');return data,dict(r.headers.items())
        except urllib.error.HTTPError as ex:raise RuntimeError('Private upload intake HTTP '+str(ex.code)) from None
    def list(self):
        raw,_=self.request('list');v=json.loads(raw);require(set(v)=={'format','uploads'} and v['format']=='ueben-upload-intake-list-1' and isinstance(v['uploads'],list) and len(v['uploads'])<=32,'Invalid intake listing')
        seen=set();rows=[]
        for r in v['uploads']:
            validate(r);require(r['source_sha'] not in seen,'Duplicate source in intake queue');seen.add(r['source_sha']);rows.append(r)
        return rows
    def read(self,row):
        raw,h=self.request('read',row,limit=MAX_PDF);h={k.lower():v for k,v in h.items()};require(h.get('x-upload-receipt-sha256')==row['receipt_sha'] and h.get('x-source-sha256')==row['source_sha'],'Upload source response scope differs')
        require(len(raw)==row['bytes'] and validate_pdf(raw)==row['source_sha'],'Exact uploaded PDF mismatch');return raw
    def ack(self,row,job):
        require(ishash(job),'Invalid durable job identity');r={'format':'ueben-upload-admitted-1','source_sha':row['source_sha'],'receipt_sha':row['receipt_sha'],'job_id':job};raw,_=self.request('ack',row,body=encoded(r));require(json.loads(raw)=={'ok':True,'state':'admitted','source_sha':row['source_sha'],'receipt_sha':row['receipt_sha'],'job_id':job},'Upload acknowledgement differs')


def schema(p):
    p.db.execute('''CREATE TABLE IF NOT EXISTS member_upload_intakes(receipt_sha TEXT PRIMARY KEY,source_sha TEXT NOT NULL,origin TEXT NOT NULL,job_id TEXT NOT NULL,receipt_json TEXT NOT NULL,state TEXT NOT NULL)''')
    p.db.execute('''CREATE TABLE IF NOT EXISTS member_upload_attempts(receipt_sha TEXT PRIMARY KEY,origin TEXT NOT NULL,state TEXT NOT NULL,reason TEXT)''')


def previous_intake(p,row,profile):
    # An admission may have committed just before a separate transport record.
    # Reuse exact retained byte/authority identity, never repeat paid work.
    found=[]
    for r in p.db.execute('SELECT j.id,i.intake_sha FROM pipeline_jobs j JOIN pipeline_intakes i ON i.job=j.id WHERE j.source_sha=? AND j.profile_sha=?',(row['source_sha'],profile)):
        m=json.loads(p.artifact(r['intake_sha']).read_text());o=m['origin']
        if o=={'provider':'upload','locator':row['source_sha'],'version':row['receipt_sha']}:
            require(m['bytes']==row['bytes'] and validate_pdf(p.artifact(row['source_sha']).read_bytes())==row['source_sha'],'Retained source mismatch');found.append(r['id'])
    require(len(set(found))<=1,'Conflicting exact upload jobs');return found[0] if found else None


def save_intake(p,row,job,origin):
    with tx(p.db):
        record=encoded(row).decode();old=p.db.execute('SELECT * FROM member_upload_intakes WHERE receipt_sha=?',(row['receipt_sha'],)).fetchone();require(old is None or old['source_sha']==row['source_sha'] and old['origin']==origin and old['job_id']==job and old['receipt_json']==record,'Conflicting upload receipt')
        p.db.execute("INSERT OR IGNORE INTO member_upload_intakes VALUES(?,?,?,?,?,'ack_pending')",(row['receipt_sha'],row['source_sha'],origin,job,record))
        p.db.execute("UPDATE member_upload_attempts SET state='committed' WHERE receipt_sha=? AND origin=?",(row['receipt_sha'],origin))


def process(p,reader,profile,*,allow_acquire=False,limit=2):
    require(ishash(profile) and type(limit) is int and 0<=limit<=2 and type(allow_acquire) is bool,'Invalid bounded upload intake mode')
    rows=reader.list();rows.sort(key=lambda r:(r['created'],r['receipt_sha']));has=p.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='member_upload_intakes'").fetchone()
    known={r['receipt_sha']:r for r in p.db.execute('SELECT * FROM member_upload_intakes')} if has else {}
    prior_attempts={r['receipt_sha']:r for r in p.db.execute('SELECT * FROM member_upload_attempts')} if p.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='member_upload_attempts'").fetchone() else {}
    for row in rows:
        validate(row);old=known.get(row['receipt_sha']);a=prior_attempts.get(row['receipt_sha']);require(old is None or old['origin']==reader.origin and old['receipt_json']==encoded(row).decode(),'Upload receipt changed origin/capability');require(a is None or a['origin']==reader.origin,'Upload attempt changed origin')
    # Recover exact already-admitted receipts independently of capacity; only
    # new source acquisitions count against the two-source scheduler window.
    recovered_rows=[];new=[]
    for row in rows:
        if row['receipt_sha'] in known:continue
        prior=previous_intake(p,row,profile)
        if prior:recovered_rows.append((row,prior))
        elif row['receipt_sha'] not in prior_attempts:new.append(row)
    planned=new[:min(limit,available_slots(p))]
    if not allow_acquire:return {'planned':len(planned),'acquired':0,'recovered':0,'acknowledged':0,'ack_pending':0,'held':0,'mode':'read_only_plan'}
    schema(p);acquired=recovered=acknowledged=held=0
    for row,prior in recovered_rows:save_intake(p,row,prior,reader.origin);recovered+=1
    # Resolve ambiguous interrupted downloads only from exact already committed
    # intake, not by repeating an unknown acquisition in every scheduled run.
    for a in prior_attempts.values():
        if a['origin']==reader.origin and a['state']=='started' and a['receipt_sha'] not in {r['receipt_sha'] for r,_ in recovered_rows}:
            with tx(p.db):p.db.execute("UPDATE member_upload_attempts SET state='held',reason='Interrupted acquisition; reconcile exact source before retry' WHERE receipt_sha=? AND state='started'",(a['receipt_sha'],))
            held+=1
    for row in planned:
        source=row['source_sha'];origin={'provider':'upload','locator':source,'version':row['receipt_sha']}
        with tx(p.db):p.db.execute("INSERT INTO member_upload_attempts VALUES(?,?,'started',NULL)",(row['receipt_sha'],reader.origin))
        try:
            raw=reader.read(row);require(len(raw)==row['bytes'] and validate_pdf(raw)==source,'Upload bytes differ from trusted receipt');access=p.put_artifact(encoded({'format':'ueben-source-access-1','source_sha':source,'origin':origin,'authorized_source':True,'purpose':'private-rehearsal-preparation'}));job,_=admit(p,raw,origin,access,profile);save_intake(p,row,job,reader.origin);acquired+=1
        except (RuntimeError,ValueError,OSError) as exc:
            # Keep source-local failure private and allow other planned uploads.
            # If admission had committed, the next run recovers that exact job.
            with tx(p.db):p.db.execute("UPDATE member_upload_attempts SET state='held',reason=? WHERE receipt_sha=? AND state='started'",(type(exc).__name__,row['receipt_sha']))
            held+=1
    # Lost acknowledgement is safe to retry; worker endpoint requires the exact
    # source/receipt/job identity and never grants rendering/publishing rights.
    for r in p.db.execute("SELECT * FROM member_upload_intakes WHERE state='ack_pending' AND origin=? ORDER BY receipt_sha",(reader.origin,)).fetchall():
        row=validate(json.loads(r['receipt_json']));require(row['receipt_sha']==r['receipt_sha'] and row['source_sha']==r['source_sha'],'Retained upload receipt differs');require(p.db.execute('SELECT 1 FROM pipeline_jobs WHERE id=? AND source_sha=?',(r['job_id'],r['source_sha'])).fetchone(),'Missing exact admitted job')
        try:reader.ack(row,r['job_id'])
        except (RuntimeError,ValueError,OSError):continue
        with tx(p.db):p.db.execute("UPDATE member_upload_intakes SET state='admitted' WHERE receipt_sha=? AND state='ack_pending'",(r['receipt_sha'],))
        acknowledged+=1
    pending=p.db.execute("SELECT COUNT(*) FROM member_upload_intakes WHERE state='ack_pending' AND origin=?",(reader.origin,)).fetchone()[0]
    return {'planned':len(planned),'acquired':acquired,'recovered':recovered,'acknowledged':acknowledged,'ack_pending':pending,'held':held,'mode':'explicit_private_acquisition'}


def publication_key(p,job,source,filename,registrar_url):
    """After caller independently checks distribution rights, reuse exact upload
    capability only for the same protected backend and admitted job.
    No request to source-register is necessary for that already queued source.
    """
    if not p.db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='member_upload_intakes'").fetchone():return None
    rows=p.db.execute('SELECT * FROM member_upload_intakes WHERE job_id=? AND source_sha=?',(job,source)).fetchall()
    require(not rows or isinstance(registrar_url,str),'Upload registration destination not explicit')
    matched=[r for r in rows if r['origin']+'/source-register'==registrar_url];require(len(matched)<=1,'Conflicting existing upload registrations')
    if not matched:return None
    r=matched[0];row=validate(json.loads(r['receipt_json']));require(r['state']=='admitted' and r['receipt_sha']==row['receipt_sha'] and row['source_sha']==source and row['filename']==filename,'Exact existing upload registration needs reconciliation');return row['queue_capability']
