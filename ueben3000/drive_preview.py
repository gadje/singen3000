"""Read-only public Drive folder metadata preview. No score bytes or queue writes.

This uses the archive's existing public HTML metadata, not authenticated Drive
Activity. Ownership is explicitly labelled as a proxy, never proof of addition.
Fail closed on schema changes. Production approval, content hashes and enqueue
are separate steps.
"""
import argparse,json,os,re,ssl,urllib.request,urllib.error
from pathlib import Path
import unicodedata
from collections import Counter,deque
from datetime import datetime,timezone

FILE_ID=re.compile(r'^[A-Za-z0-9_-]{10,150}$')
OWNER_ID=re.compile(r'^\d{10,30}$')
FOLDER='application/vnd.google-apps.folder'
PDF='application/pdf'
MUSIC='application/x-musescore'
MAX_HTML=12*1024*1024
MAX_FOLDERS=100
MAX_FILES=3000

class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
def check(ok,message):
    if not ok:raise ValueError(message)
def unescape_js(s):
    # Decode literal escaping only; never execute HTML script.
    def decode(m):
        key=m.group(0)[1:]
        if key.startswith(('x','u')):return chr(int(key[1:],16))
        return {"'":"'","/":"/",'"':'"','\\':'\\','n':'\n','r':'\r','t':'\t','b':'\b','f':'\f'}[key]
    pattern=r'\\(?:x[0-9a-fA-F]{2}|u[0-9a-fA-F]{4}|[\\"\'/nrtbf])'
    # JS literal may contain JSON escapes for surrogate pairs or quote signs.
    return re.sub(pattern,decode,s)
def parse(html,parent):
    matches=re.findall(r"_DRIVE_ivd'\]\s*=\s*'((?:\\.|[^'\\])*)'\s*;",html)
    check(len(matches)==1,'Drive public-folder metadata absent or ambiguous')
    raw=json.loads(unescape_js(matches[0]))
    check(isinstance(raw,list) and raw and isinstance(raw[0],list),'Drive folder metadata schema changed')
    records=[]
    for row in raw[0]:
        check(isinstance(row,list) and len(row)>14 and isinstance(row[0],str) and FILE_ID.fullmatch(row[0])
              and isinstance(row[1],list) and parent in row[1] and isinstance(row[2],str) and row[2] and isinstance(row[3],str),'Drive file metadata schema changed')
        ids=set()
        owner=row[14]
        if isinstance(owner,list):
            for entry in owner:
                if isinstance(entry,list):
                    # Recognise only the previously verified per-file owner fields.
                    for idx in (1,10):
                        if idx<len(entry) and isinstance(entry[idx],str) and OWNER_ID.fullmatch(entry[idx]):ids.add(entry[idx])
        records.append({'file_id':row[0],'filename':row[2],'mime':row[3],'parent_id':parent,'owner_ids':sorted(ids)})
    return records
def fetch(folder):
    check(FILE_ID.fullmatch(folder),'Invalid folder ID')
    # No credentials or arbitrary URL. Follow no redirects; public preview only.
    request=urllib.request.Request('https://drive.google.com/drive/folders/'+folder,headers={'User-Agent':'Mozilla/5.0','Accept':'text/html'})
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    with opener.open(request,timeout=40) as r:
        html=r.read(MAX_HTML+1)
    check(len(html)<=MAX_HTML,'Folder response exceeds metadata limit')
    return html.decode('utf-8')
def inventory(folder,fetcher=fetch):
    pending=deque([folder]);visited=set();files={}
    while pending:
        parent=pending.popleft()
        if parent in visited:continue
        check(len(visited)<MAX_FOLDERS,'Too many nested folders')
        visited.add(parent)
        for row in parse(fetcher(parent),parent):
            ident=row['file_id']
            if ident in files:
                # A repeated ID may have another listed parent. Do not treat it
                # as another score or resolve conflicting metadata by guessing.
                old=files[ident]
                check(all(old[k]==row[k] for k in ('filename','mime','owner_ids')),'Conflicting duplicate Drive metadata')
                continue
            files[ident]=row
            check(len(files)<=MAX_FILES,'Metadata file limit reached')
            if row['mime']==FOLDER:pending.append(ident)
    return list(files.values()),len(visited)
def title_key(name):
    value=unicodedata.normalize('NFKC',str(name)).casefold()
    value=re.sub(r'\.(?:pdf|mscz)
    check(owner_ids and all(OWNER_ID.fullmatch(i) for i in owner_ids),'Private verified owner IDs required')
    h=history or {};prior={r['file_id']:r for r in h.get('archive',{}).get('eligible_candidates',[]) if 'file_id'in r}
    published={r.get('source_drive_id'):r for r in h.get('published_refresh',[]) if r.get('source_drive_id')}
    # Metadata cannot resolve different arrangements with the same title.
    # Hold a newly encountered matching title, and do not silently merge it.
    titles=Counter(title_key(r['filename']) for r in rows if r['mime']==PDF)
    prior_titles={title_key(r.get('filename','')) for r in prior.values()}|{title_key(r.get('title','')) for r in h.get('published_refresh',[])}
    out=[]
    for row in rows:
        rec=dict(row);rec['owner_match']=set(rec.pop('owner_ids'))==set(owner_ids)
        rec['addition_proof']='unavailable (ownership metadata only)'
        hist=prior.get(row['file_id']);rec['previously_seen']=hist is not None
        if row['mime']==FOLDER:status='folder'
        elif row['mime']!=PDF:status='supplement only' if row['mime']==MUSIC and rec['owner_match'] else 'not a PDF'
        elif not rec['owner_match']:status='excluded: other or unknown owner'
        elif row['file_id'] in published:status='hold: previously published exact file ID'
        elif hist and 'published cohort' in (hist.get('queue_note') or ''):status='hold: previously published record'
        elif hist and 'possible matching' in (hist.get('queue_note') or ''):status='hold: possible duplicate edition'
        elif hist and 'non-score' in (hist.get('queue_note') or ''):status='hold: potential non-score'
        elif not hist and (title_key(row['filename']) in prior_titles or titles[title_key(row['filename'])]>1):status='hold: possible duplicate title; verify edition'
        elif owner_proxy:status='provisional eligible: owner proxy, content and rights not yet checked'
        elif not hist:status='review: newly seen metadata; verify source/provenance'
        else:status='review: owner proxy only; addition unverified'
        rec['status']=status
        out.append(rec)
    return sorted(out,key=lambda r:(r['filename'].casefold(),r['file_id']))
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--history',type=Path);p.add_argument('--out',required=True,type=Path);p.add_argument('--owner-proxy',action='store_true');a=p.parse_args()
    folder=os.environ.get('UEBEN_DRIVE_FOLDER_ID','');owners=set(os.environ.get('UEBEN_DRIVE_OWNER_IDS','').split(','));check(FILE_ID.fullmatch(folder),'Private Drive folder ID required')
    h=json.loads(a.history.read_text()) if a.history else None
    rows,count=inventory(folder);result=classify(rows,owners,h,a.owner_proxy)
    report={'format':'ueben-drive-metadata-preview-1','checked_at':datetime.now(timezone.utc).isoformat(),'folders_scanned':count,'counts':dict(Counter(r['status'] for r in result)),'files':result,'score_bytes_downloaded':0,'queued':0,'note':'Public folder metadata only. No verified addition actor, no content SHA, no queue writes.'}
    os.umask(0o077)
    with a.out.open('x') as f:json.dump(report,f,indent=2,ensure_ascii=False)
    print(json.dumps({k:v for k,v in report.items() if k!='files'},indent=2))
if __name__=='__main__':main()
,'',value)
    return ' '.join(re.findall(r'\w+',value))

def classify(rows,owner_ids,history=None,owner_proxy=False):
    check(owner_ids and all(OWNER_ID.fullmatch(i) for i in owner_ids),'Private verified owner IDs required')
    h=history or {};prior={r['file_id']:r for r in h.get('archive',{}).get('eligible_candidates',[]) if 'file_id'in r}
    published={r.get('source_drive_id'):r for r in h.get('published_refresh',[]) if r.get('source_drive_id')}
    out=[]
    for row in rows:
        rec=dict(row);rec['owner_match']=set(rec.pop('owner_ids'))==set(owner_ids)
        rec['addition_proof']='unavailable (ownership metadata only)'
        hist=prior.get(row['file_id']);rec['previously_seen']=hist is not None
        if row['mime']==FOLDER:status='folder'
        elif row['mime']!=PDF:status='supplement only' if row['mime']==MUSIC and rec['owner_match'] else 'not a PDF'
        elif not rec['owner_match']:status='excluded: other or unknown owner'
        elif row['file_id'] in published:status='hold: previously published exact file ID'
        elif hist and 'published cohort' in (hist.get('queue_note') or ''):status='hold: previously published record'
        elif hist and 'possible matching' in (hist.get('queue_note') or ''):status='hold: possible duplicate edition'
        elif hist and 'non-score' in (hist.get('queue_note') or ''):status='hold: potential non-score'
        elif not hist:status='review: newly seen metadata; verify source/provenance'
        elif owner_proxy:status='provisional eligible: owner proxy, content and rights not yet checked'
        else:status='review: owner proxy only; addition unverified'
        rec['status']=status
        out.append(rec)
    return sorted(out,key=lambda r:(r['filename'].casefold(),r['file_id']))
def main():
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--history',type=Path);p.add_argument('--out',required=True,type=Path);p.add_argument('--owner-proxy',action='store_true');a=p.parse_args()
    folder=os.environ.get('UEBEN_DRIVE_FOLDER_ID','');owners=set(os.environ.get('UEBEN_DRIVE_OWNER_IDS','').split(','));check(FILE_ID.fullmatch(folder),'Private Drive folder ID required')
    h=json.loads(a.history.read_text()) if a.history else None
    rows,count=inventory(folder);result=classify(rows,owners,h,a.owner_proxy)
    report={'format':'ueben-drive-metadata-preview-1','checked_at':datetime.now(timezone.utc).isoformat(),'folders_scanned':count,'counts':dict(Counter(r['status'] for r in result)),'files':result,'score_bytes_downloaded':0,'queued':0,'note':'Public folder metadata only. No verified addition actor, no content SHA, no queue writes.'}
    os.umask(0o077)
    with a.out.open('x') as f:json.dump(report,f,indent=2,ensure_ascii=False)
    print(json.dumps({k:v for k,v in report.items() if k!='files'},indent=2))
if __name__=='__main__':main()
