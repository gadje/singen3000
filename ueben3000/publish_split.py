"""Noninteractive, exact-package private publishing client; offline by default."""
import argparse,hashlib,json,os,re,ssl,subprocess,urllib.parse,urllib.request,urllib.error
from pathlib import Path
ROOT=Path(__file__).resolve().parent
LIMIT=22*1024*1024;STEM_MAX=20*1024*1024;TOTAL_MAX=160*1024*1024
HEX=re.compile(r'^[0-9a-f]{64}$')
class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None
def sha(raw):return hashlib.sha256(raw).hexdigest()
def checked(directory,*,private_preview=False):
    raw=(directory/'manifest.json').read_bytes()
    if len(raw)>LIMIT:raise ValueError('Manifest limit exceeded')
    receipt=json.loads((directory/'receipt.json').read_text());m=json.loads(raw)
    permitted=(receipt.get('distribution_permission_confirmed') is True and receipt.get('private_preview_only') is not True) or (private_preview is True and receipt.get('distribution_permission_confirmed') is False and receipt.get('private_preview_only') is True)
    if (receipt.get('format')!='ueben-player-receipt-split-1' or receipt.get('status')!='Prepared, not published' or not permitted or receipt.get('mp3_bitrate_kbps')!=96 or receipt.get('payload_sha256')!=sha(raw) or receipt.get('size_bytes')!=len(raw) or receipt.get('audio')!=m.get('audio') or receipt.get('source_sha256')!=m.get('metadata',{}).get('sha256')):
        raise ValueError('Receipt does not match exact approved split package')
    subprocess.run(['node',str(ROOT/'validate_split.mjs')],input=raw,check=True,timeout=60)
    total=0
    for i,d in enumerate(m['audio']):
        p=directory/f'part-{i}.mp3'
        if not p.is_file() or p.is_symlink() or p.stat().st_size!=d['bytes'] or not 64<=d['bytes']<=STEM_MAX:raise ValueError('Stem size mismatch')
        with p.open('rb') as f:
            if hashlib.file_digest(f,'sha256').hexdigest()!=d['sha256']:raise ValueError('Stem identity mismatch')
        total+=d['bytes']
    if total>TOTAL_MAX:raise ValueError('Audio total exceeded')
    return raw,receipt
def origin(value,local=False):
    u=urllib.parse.urlsplit(value)
    if u.username or u.password or u.path not in ('','/') or u.query or u.fragment or not u.hostname:raise ValueError('Expected configured publisher origin')
    if local:
        if u.scheme!='http' or u.hostname!='127.0.0.1' or not u.port:raise ValueError('Local test requires loopback only')
    elif u.scheme!='https':raise ValueError('HTTPS required')
    return u.scheme+'://'+u.netloc
def submit(directory,site,secret,key,local=False,*,platform_token=None):
    raw,r=checked(directory)
    if not HEX.fullmatch(secret) or not HEX.fullmatch(key):raise ValueError('Expected dedicated service and exact score-job capabilities')
    if not local and origin(site)!=origin(os.environ.get('UEBEN_PUBLISH_ORIGIN','')):raise ValueError('Only configured origin is authorized')
    base=origin(site,local)+'/render-publish';src=r['source_sha256'];package=r['payload_sha256']
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    def call(action,body=None,content_type='application/json',part=None,read=False):
        url=base+'?action='+action+('' if part is None else '&part='+str(part))
        headers={'User-Agent':'Ueben3000Publisher/1.0','Authorization':'Bearer '+secret,'X-Source-SHA256':src,'X-Package-SHA256':package,'X-Score-Job-Key':key}
        # Optional Sites dispatch service access for an owner-private stage.
        # It is scoped to the exact configured HTTPS origin and is never sent
        # on local tests, redirects or to any other origin.
        bypass=platform_token if platform_token is not None else os.environ.get('UEBEN_SITES_BYPASS_TOKEN','')
        if bypass and not local:headers['OAI-Sites-Authorization']='Bearer '+bypass
        if not read:headers['Content-Type']=content_type
        req=urllib.request.Request(url,data=body,headers=headers,method='GET' if read else 'POST')
        try:
            with opener.open(req,timeout=90) as response:
                result=json.loads(response.read(65536))
                if response.status not in (200,201) or result.get('ok') is not True:raise ValueError('Invalid receipt')
                return result
        except (urllib.error.URLError,TimeoutError) as e:
            raise RuntimeError(f'Publication interrupted: {action} HTTP {getattr(e,"code","unknown")}; rerun only exact package after checking status') from None
    def receipt(result,state):
        if result.get('state')!=state or result.get('sha256')!=src or result.get('payload_sha256')!=package:raise RuntimeError('Publication receipt not confirmed')
    status=call('status',read=True)
    if status.get('state')=='Published':receipt(status,'Published');return status
    if status.get('state') not in ('Queued','Publishing'):raise RuntimeError('Unexpected publication status')
    receipt(call('begin',raw),'Publishing')
    for d in r['audio']:
        i=d['part'];result=call('audio',(directory/f'part-{i}.mp3').read_bytes(),'audio/mpeg',i)
        if result.get('part')!=i or result.get('sha256')!=d['sha256']:raise RuntimeError('Stem receipt mismatch')
    receipt(call('finalize',b''),'Published')
    final=call('status',read=True);receipt(final,'Published');return final
if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--package',type=Path,required=True);p.add_argument('--publish',action='store_true');p.add_argument('--local-test',action='store_true');a=p.parse_args()
    if not a.publish:checked(a.package);print('Validated locally; nothing sent')
    else:
        final=submit(a.package,os.environ.get('UEBEN_PUBLISH_ORIGIN',''),os.environ.get('UEBEN_PUBLISH_SECRET',''),os.environ.get('UEBEN_SCORE_JOB_KEY',''),a.local_test)
        print('Confirmed exact split publication:',final['sha256'])

