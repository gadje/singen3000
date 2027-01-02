"""Private source-registration adapter; no transfer until explicit rights checks.
Stable credentials are provided by the caller; per-source queue tokens are
persisted once in the private SQLite ledger, never GitHub or public logs.
"""
import json,secrets,urllib.request,urllib.parse,urllib.error
from pipeline import require,ishash,tx,now
from pipeline_intake import source_manifest,attach_rights
from review_client import NoRedirect

class SourceRegistrar:
    def __init__(self,origin,secret,*,platform_token=None,local_test=False):
        u=urllib.parse.urlsplit(origin)
        require(bool(u.hostname) and not u.username and not u.password and not u.query and not u.fragment and u.path in ('','/') and (u.scheme=='https' or local_test and u.scheme=='http' and u.hostname in ('localhost','127.0.0.1')),'Invalid registration origin')
        require(ishash(secret),'Missing private registration credential')
        self.url=origin.rstrip('/')+'/source-register';self.secret=secret;self.platform_token=platform_token
        self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def upload(self,source,key,name,pdf):
        require(ishash(source) and ishash(key),'Invalid source capability')
        headers={'User-Agent':'Ueben3000SourceRegistration/1.0','Accept':'application/json','Authorization':'Bearer '+self.secret,'Content-Type':'application/pdf','X-Source-SHA256':source,'X-Score-Job-Key':key,'X-Name':urllib.parse.quote(name,safe='')}
        if self.platform_token:headers['OAI-Sites-Authorization']='Bearer '+self.platform_token
        try:
            with self.opener.open(urllib.request.Request(self.url,data=pdf,headers=headers,method='POST'),timeout=90) as r:
                require(r.geturl()==self.url,'Source registration redirect prohibited')
                raw=r.read(8193);require(len(raw)<=8192,'Oversized registration receipt')
        except urllib.error.HTTPError as error:
            raise RuntimeError('Source registration HTTP '+str(error.code)) from None
        receipt=json.loads(raw);require(receipt=={'ok':True,'id':source,'state':'Queued'},'Registration receipt scope differs');return receipt

def register_for_publication(p,job,filename,registrar):
    """Use only after rights and source stage pass, outside any public context.
    Existing published items require separate revision-safe publication.
    """
    _,m=source_manifest(p,job);source=m['source_sha']
    require(p.stage(job,'source')['state']=='done' and p.stage(job,'rights')['state']=='done','Source and rights checks must pass before transfer')
    row=p.db.execute('SELECT rights_sha FROM pipeline_rights WHERE job=?',(job,)).fetchone();require(row is not None,'Missing rights')
    rights=json.loads(p.artifact(attach_rights(p,job,row['rights_sha'])).read_text());require(rights['private_render_permission'] and rights['distribution_permission'],'Source not cleared for registration on rehearsal backend')
    require(isinstance(filename,str) and filename.lower().endswith('.pdf') and 5<=len(filename)<=200 and not any(ord(c)<32 or c in '/\\' for c in filename),'Invalid private filename')
    # A verified upload already has a capability at this same destination.
    # Reuse only after the independent distribution-rights gate above.
    from upload_intake_client import publication_key
    existing=publication_key(p,job,source,filename,getattr(registrar,'url',None))
    if existing is not None:return existing
    p.db.execute('''CREATE TABLE IF NOT EXISTS source_registrations(source_sha TEXT PRIMARY KEY,filename TEXT NOT NULL,job_key TEXT NOT NULL,state TEXT NOT NULL,updated REAL NOT NULL)''')
    with tx(p.db):
        row=p.db.execute('SELECT * FROM source_registrations WHERE source_sha=?',(source,)).fetchone()
        if not row:
            p.db.execute("INSERT INTO source_registrations VALUES(?,?,?,'pending',?)",(source,filename,secrets.token_hex(32),now()))
            row=p.db.execute('SELECT * FROM source_registrations WHERE source_sha=?',(source,)).fetchone()
        require(row['filename']==filename,'Source registration name conflict; reconcile')
        key=row['job_key'];state=row['state']
    if state=='queued':return key
    require(state=='pending','Source registration needs reconciliation')
    registrar.upload(source,key,filename,p.artifact(source).read_bytes())
    with tx(p.db):p.db.execute("UPDATE source_registrations SET state='queued',updated=? WHERE source_sha=? AND job_key=? AND state='pending'",(now(),source,key))
    return key
