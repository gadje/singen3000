"""Authorized Drive PDF acquisition from the owner's already selected folder.
No external search, no public download fallback, no owner/rights inference.
A stable read-only Drive identity must first be provisioned by the owner.
"""
import hashlib,json,urllib.parse,urllib.request,urllib.error
from pathlib import Path
from drive_preview import FILE_ID,OWNER_ID,PDF
from drive_intake import config, fingerprint
from pipeline import require
from pipeline_intake import MAX_PDF,validate_pdf,admit,encoded
from review_client import NoRedirect
BASE='https://www.googleapis.com/drive/v3/files/'
LIST=BASE.rstrip('/')
FIELDS='id,name,mimeType,parents,owners(permissionId),version,md5Checksum,size,trashed,driveId,capabilities(canDownload)'
# Decode only known, non-sensitive API reason enums. Never emit response
# messages, project names/numbers, account emails, headers, or file IDs.
DRIVE_REASONS={
 'accessNotConfigured':'SERVICE_DISABLED','SERVICE_DISABLED':'SERVICE_DISABLED',
 'insufficientPermissions':'INSUFFICIENT_SCOPE','ACCESS_TOKEN_SCOPE_INSUFFICIENT':'INSUFFICIENT_SCOPE',
 'appNotAuthorizedToFile':'FILE_ACCESS_DENIED','insufficientFilePermissions':'FILE_ACCESS_DENIED',
 'domainPolicy':'DOMAIN_POLICY','forbidden':'FORBIDDEN','PERMISSION_DENIED':'FORBIDDEN',
 'rateLimitExceeded':'RATE_LIMIT','userRateLimitExceeded':'RATE_LIMIT','dailyLimitExceeded':'RATE_LIMIT',
 'BILLING_DISABLED':'BILLING_DISABLED','accountDisabled':'ACCOUNT_DISABLED','notFound':'NOT_FOUND'
}
def drive_error_reason(raw):
    try:
        error=json.loads(raw)['error']
        details=error.get('details',[]);errors=error.get('errors',[])
        reasons=[x.get('reason') for x in details+errors if isinstance(x,dict)]
        mapped=[DRIVE_REASONS[r] for r in reasons if isinstance(r,str) and r in DRIVE_REASONS]
        # Prefer specific known reasons over a generic forbidden status.
        return next((v for v in mapped if v!='FORBIDDEN'),mapped[0] if mapped else 'UNKNOWN')
    except (ValueError,TypeError,KeyError,AttributeError):return 'UNKNOWN'

class DriveReader:
    def __init__(self,access_token):
        require(callable(access_token) or isinstance(access_token,str) and 0<len(access_token)<8192 and not any(c.isspace() for c in access_token),'Missing authorized Drive read-only access token')
        self.token=access_token;self.opener=urllib.request.build_opener(urllib.request.ProxyHandler({}),NoRedirect())
    def _get(self,ident,params,limit):
        require(FILE_ID.fullmatch(ident) is not None,'Invalid private Drive source identity')
        return self._request(BASE+ident,params,limit)
    def _request(self,endpoint,params,limit):
        require(endpoint==LIST or endpoint.startswith(BASE) and FILE_ID.fullmatch(endpoint[len(BASE):]),'Unexpected API endpoint')
        token=self.token() if callable(self.token) else self.token
        require(isinstance(token,str) and 0<len(token)<8192 and not any(c.isspace() for c in token),'Missing authorized access token')
        url=endpoint+'?'+urllib.parse.urlencode(params);headers={'Authorization':'Bearer '+token,'User-Agent':'Ueben3000DriveSource/1.0','Accept':'application/json' if 'fields' in params else 'application/pdf'}
        try:
            with self.opener.open(urllib.request.Request(url,headers=headers),timeout=90) as r:
                require(r.geturl()==url,'Drive redirect prohibited');raw=r.read(limit+1);require(len(raw)<=limit,'Drive response exceeds limit');return raw
        except urllib.error.HTTPError as ex:
            try:reason=drive_error_reason(ex.read(16384))
            except Exception:reason='UNKNOWN'
            operation='LIST' if endpoint==LIST else 'MEDIA' if params.get('alt')=='media' else 'METADATA'
            raise RuntimeError(f'Authorized Drive source HTTP {ex.code} {operation} {reason}') from None
    def metadata(self,ident):return json.loads(self._get(ident,{'fields':FIELDS},16384))
    def media(self,ident):return self._get(ident,{'alt':'media'},MAX_PDF)
    def children(self,parent,page_token=None):
        require(FILE_ID.fullmatch(parent),'Invalid scoped folder')
        params={'q':"'"+parent+"' in parents and trashed = false",'corpora':'user','spaces':'drive','pageSize':'1000','fields':'nextPageToken,incompleteSearch,files(id,name,mimeType,parents,owners(permissionId),trashed,driveId)'}
        if page_token is not None:
            require(isinstance(page_token,str) and 0<len(page_token)<8192,'Invalid page token')
            params['pageToken']=page_token
        return json.loads(self._request(LIST,params,4*1024*1024))

def scope(meta,ident,row,cfg,permission_ids=None):
    require(isinstance(meta,dict) and meta.get('id')==ident and meta.get('mimeType')==PDF and meta.get('trashed') is False and not meta.get('driveId') and meta.get('capabilities',{}).get('canDownload') is True,'Drive source unavailable or not downloadable PDF')
    require(meta.get('name')==row['filename'] and meta.get('parents')==[row['parent_id']],'Drive source name or parent changed; refresh discovery')
    owners=meta.get('owners');require(isinstance(owners,list) and all(isinstance(x,dict) and OWNER_ID.fullmatch(str(x.get('permissionId',''))) for x in owners),'Missing authoritative owner IDs')
    expected=set(cfg['owner_ids']) if permission_ids is None else set(permission_ids)
    require(expected and expected<=set(cfg['owner_ids']) and {x['permissionId'] for x in owners}==expected,'Drive ownership filter changed')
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
    from drive_authorized_inventory import mapped_permissions
    permissions=mapped_permissions(drive_db,cfg)
    before=reader.metadata(ident);size,version,md5=scope(before,ident,row,cfg,permissions);raw=reader.media(ident);actual=validate_pdf(raw)
    require(len(raw)==int(size) and hashlib.md5(raw,usedforsecurity=False).hexdigest()==md5,'Exact Drive content changed')
    after=reader.metadata(ident);require(scope(after,ident,row,cfg,permissions)==(size,version,md5),'Drive version changed during retrieval')
    require(row['score_sha256'] in (None,actual),'Existing Drive source bytes changed; reconcile edition before admission')
    origin={'provider':'drive','locator':ident,'version':version};proof=p.put_artifact(encoded({'format':'ueben-source-access-1','source_sha':actual,'origin':origin,'authorized_source':True,'purpose':'private-rehearsal-preparation'}))
    job,created=admit(p,raw,origin,proof,profile_sha,drive_db=drive_db)
    with drive_db:
        drive_db.execute('UPDATE drive_candidates SET score_sha256=? WHERE file_id=? AND active=1',(actual,ident))
    return job,created
