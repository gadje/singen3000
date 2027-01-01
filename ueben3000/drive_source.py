"""Authorized Drive PDF acquisition from the owner's already selected folder.
No external search, no public download fallback, no owner/rights inference.
A stable read-only Drive identity must first be provisioned by the owner.
"""
import hashlib,json,urllib.parse,urllib.request,urllib.error
from pathlib import Path
from drive_preview import FILE_ID,OWNER_ID,PDF
from drive_intake import config
from pipeline import require
from pipeline_intake import MAX_PDF,validate_pdf,admit,encoded
from review_client import NoRedirect
BASE='https://www.googleapis.com/drive/v3/files/'
FIELDS='id,name,mimeType,parents,owners(permissionId),version,md5Checksum,size,trashed,capabilities(canDownload)'
class DriveReader:
    def __init__(self,access_token):
        require(isinstance(access_token,str) and 0<len(access_token)<8192 and not any(c.isspace() for c in access_token),'Missing authorized Drive read-only access token')
        self.token=access_token;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def _get(self,ident,params,limit):
        require(FILE_ID.fullmatch(ident) is not None,'Invalid private Drive source identity')
        url=BASE+ident+'?'+urllib.parse.urlencode(params);headers={'Authorization':'Bearer '+self.token,'User-Agent':'Ueben3000DriveSource/1.0','Accept':'application/json' if 'fields' in params else 'application/pdf'}
        try:
            with self.opener.open(urllib.request.Request(url,headers=headers),timeout=90) as r:
                require(r.geturl()==url,'Drive redirect prohibited');raw=r.read(limit+1);require(len(raw)<=limit,'Drive response exceeds limit');return raw
        except urllib.error.HTTPError as ex:raise RuntimeError('Authorized Drive source HTTP '+str(ex.code)) from None
    def metadata(self,ident):return json.loads(self._get(ident,{'fields':FIELDS},16384))
    def media(self,ident):return self._get(ident,{'alt':'media'},MAX_PDF)

def scope(meta,ident,row,cfg):
    require(isinstance(meta,dict) and meta.get('id')==ident and meta.get('mimeType')==PDF and meta.get('trashed') is False and meta.get('capabilities',{}).get('canDownload') is True,'Drive source unavailable or not downloadable PDF')
    require(meta.get('name')==row['filename'] and row['parent_id'] in meta.get('parents',[]),'Drive source name or parent changed; refresh discovery')
    owners=meta.get('owners');require(isinstance(owners,list) and all(isinstance(x,dict) and OWNER_ID.fullmatch(str(x.get('permissionId',''))) for x in owners),'Missing authoritative owner IDs')
    require({x['permissionId'] for x in owners}==set(cfg['owner_ids']),'Drive ownership filter changed')
    size=meta.get('size');version=meta.get('version');md5=meta.get('md5Checksum')
    require(isinstance(size,str) and size.isdigit() and 20<=int(size)<=MAX_PDF and isinstance(version,str) and version.isdigit() and isinstance(md5,str) and len(md5)==32 and all(c in '0123456789abcdef' for c in md5),'Unsupported Drive content metadata')
    return size,version,md5

def acquire(p,drive_db,raw_config,reader,ident,profile_sha,*,authorized_source):
    """Only a trusted configured Drive adapter can assert authorized_source.
    The owner filter is a provenance rule, not distribution permission.
    A later independent rights stage controls rendering and remote processing.
    """
    require(authorized_source is True,'Explicit authorized folder/source scope required');cfg=config(raw_config);require(FILE_ID.fullmatch(ident) is not None,'Invalid Drive candidate')
    drive_db.row_factory=__import__('sqlite3').Row
    row=drive_db.execute('SELECT * FROM drive_candidates WHERE file_id=?',(ident,)).fetchone()
    require(row is not None and row['active']==1 and row['classification'].startswith('provisional eligible:'),'Candidate not eligible; no download')
    before=reader.metadata(ident);size,version,md5=scope(before,ident,row,cfg);raw=reader.media(ident);actual=validate_pdf(raw)
    require(len(raw)==int(size) and hashlib.md5(raw,usedforsecurity=False).hexdigest()==md5,'Exact Drive content changed')
    after=reader.metadata(ident);require(scope(after,ident,row,cfg)==(size,version,md5),'Drive version changed during retrieval')
    require(row['score_sha256'] in (None,actual),'Existing Drive source bytes changed; reconcile edition before admission')
    origin={'provider':'drive','locator':ident,'version':version};proof=p.put_artifact(encoded({'format':'ueben-source-access-1','source_sha':actual,'origin':origin,'authorized_source':True,'purpose':'private-rehearsal-preparation'}))
    job,created=admit(p,raw,origin,proof,profile_sha,drive_db=drive_db)
    with drive_db:
        drive_db.execute('UPDATE drive_candidates SET score_sha256=? WHERE file_id=? AND active=1',(actual,ident))
    return job,created
