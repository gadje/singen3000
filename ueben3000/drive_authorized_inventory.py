"""Authenticated, scoped metadata discovery and exact owner-ID mapping.

Public metadata recorded two identifiers from each same owner entry. Drive's
official API exposes permissionId only. Never assume that they are two owners
or weaken the filter blindly. Prove a single consistent official ID set via
cross-match of existing approved and excluded exact file IDs, then persist an
immutable config-bound proof. No score bytes are fetched in this adapter.
"""
import json
from collections import deque
from drive_preview import FILE_ID,OWNER_ID,MAX_FILES,MAX_FOLDERS,FOLDER,PDF,classify
from drive_intake import fingerprint,bootstrapped_history,apply
from pipeline import require,digest
def permissions(row):
    owners=row.get('owners') or []
    require(isinstance(owners,list) and all(isinstance(x,dict) and isinstance(x.get('permissionId'),str) and OWNER_ID.fullmatch(x['permissionId']) for x in owners),'Invalid authoritative owner metadata')
    return sorted({x['permissionId'] for x in owners})
def inventory(reader,root):
    require(FILE_ID.fullmatch(root),'Invalid authorized root')
    first=reader.metadata(root)
    require(first.get('id')==root and first.get('mimeType')==FOLDER and first.get('trashed') is False and not first.get('driveId'),'Expected authorized ordinary Drive folder, not shared drive')
    pending=deque([root]);visited=set();files={}
    while pending:
        parent=pending.popleft()
        if parent in visited:continue
        require(len(visited)<MAX_FOLDERS,'Too many nested folders')
        visited.add(parent);token=None;seen_tokens=set()
        while True:
            page=reader.children(parent,token)
            require(isinstance(page,dict) and page.get('incompleteSearch') is not True and isinstance(page.get('files'),list),'Incomplete authorized listing')
            for raw in page['files']:
                ident=raw.get('id');name=raw.get('name');mime=raw.get('mimeType')
                require(isinstance(ident,str) and FILE_ID.fullmatch(ident) and isinstance(name,str) and bool(name) and isinstance(mime,str)
                        and raw.get('parents')==[parent] and raw.get('trashed') is False and not raw.get('driveId'),'Unexpected folder metadata or shared-drive item')
                require(ident not in files and ident!=root,'Duplicate/cyclic folder metadata')
                files[ident]={'file_id':ident,'filename':name,'mime':mime,'parent_id':parent,'owner_ids':permissions(raw)}
                require(len(files)<=MAX_FILES,'Authorized listing too large')
                if mime==FOLDER:pending.append(ident)
            token=page.get('nextPageToken')
            if token is None:break
            require(isinstance(token,str) and token and token not in seen_tokens and len(seen_tokens)<MAX_FILES,'Invalid listing pagination')
            seen_tokens.add(token)
    return list(files.values()),len(visited)
def prove_mapping(db,cfg,public_rows,api_rows):
    """Only call after independent real metadata scans of the same selected folder."""
    approved=set(cfg['owner_ids'])
    a={r['file_id']:r for r in public_rows if r['mime']==PDF};b={r['file_id']:r for r in api_rows if r['mime']==PDF}
    require(len(a)==len([r for r in public_rows if r['mime']==PDF]) and a.keys()==b.keys(),'Authorized and previous metadata coverage differ; reconcile')
    positive=[];negative=[]
    for ident,row in a.items():
        other=b[ident]
        require(all(row[k]==other[k] for k in ('filename','mime','parent_id')),'Metadata changed during mapping')
        expected=set(row['owner_ids']);actual=set(other['owner_ids'])
        if expected==approved:positive.append((ident,actual))
        else:negative.append((ident,actual))
    require(len(positive)>=2 and len(negative)>=1,'Insufficient independent owner mapping examples')
    match=positive[0][1]
    require(match and match<=approved and all(v==match for _,v in positive) and all(v!=match and not v.intersection(match) for _,v in negative),'Owner mapping is inconsistent or would widen the approved filter')
    proof={'format':'ueben-drive-owner-permission-map-1','config_sha':fingerprint(cfg),'permission_ids':sorted(match),
           'positive':len(positive),'negative':len(negative),'public_sha':digest(sorted(public_rows,key=lambda r:r['file_id'])),'authorized_sha':digest(sorted(api_rows,key=lambda r:r['file_id']))}
    db.execute('CREATE TABLE IF NOT EXISTS drive_owner_mapping(singleton INTEGER PRIMARY KEY CHECK(singleton=1), proof TEXT NOT NULL)')
    with db:
        row=db.execute('SELECT proof FROM drive_owner_mapping WHERE singleton=1').fetchone()
        require(row is None or json.loads(row[0])==proof,'Existing mapping differs; explicit reconciliation required')
        db.execute('INSERT OR IGNORE INTO drive_owner_mapping VALUES(1,?)',(json.dumps(proof,sort_keys=True),))
    return proof
def mapped_permissions(db,cfg):
    if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='drive_owner_mapping'").fetchone():return None
    row=db.execute('SELECT proof FROM drive_owner_mapping WHERE singleton=1').fetchone()
    if row is None:return None
    proof=json.loads(row[0]);require(proof.get('format')=='ueben-drive-owner-permission-map-1' and proof.get('config_sha')==fingerprint(cfg),'Owner proof is not bound to approved config')
    ids=set(proof.get('permission_ids',[]));require(ids and ids<=set(cfg['owner_ids']) and proof.get('positive',0)>=2 and proof.get('negative',0)>=1,'Invalid owner proof')
    return ids
def refresh(db,cfg,reader):
    owners=mapped_permissions(db,cfg);require(owners is not None,'Official owner mapping must be proven first')
    history=bootstrapped_history(db,cfg)
    rows,n=inventory(reader,cfg['folder_id'])
    classified=classify(rows,owners,history,True)
    return n,apply(db,classified)
