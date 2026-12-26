"""Explicit, operator-only publication client. Defaults to local validation only."""
import argparse
import getpass
import hashlib
import json
from pathlib import Path
import re
import ssl
import urllib.error
import urllib.parse
import urllib.request
import subprocess

ROOT=Path(__file__).resolve().parent
LIMIT=22*1024*1024


class NoRedirect(urllib.request.HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs): return None


def checked(payload,receipt):
    if not payload.is_file() or payload.stat().st_size>LIMIT: raise ValueError('Missing or oversized payload')
    raw=payload.read_bytes(); r=json.loads(receipt.read_text()); d=json.loads(raw)
    if r.get('format')!='ueben-player-receipt-1' or r.get('status')!='Prepared, not published' or r.get('distribution_permission_confirmed') is not True or r.get('payload_sha256')!=hashlib.sha256(raw).hexdigest() or r.get('source_sha256')!=d.get('sha256') or r.get('size_bytes')!=len(raw):
        raise ValueError('Receipt does not match approved package')
    subprocess.run(['node',str(ROOT/'validate_player.mjs')],input=raw,check=True,timeout=60)
    return raw,r


def origin(value):
    u=urllib.parse.urlsplit(value)
    if u.scheme!='https' or not u.hostname or u.username or u.password or u.path not in ('','/') or u.query or u.fragment:
        raise ValueError('Expected an HTTPS Site origin without a path or credentials')
    return 'https://'+u.netloc


def submit(site,raw,receipt,upload,key=None):
    if not re.fullmatch(r'\d{13}\.[a-f0-9]{64}',upload): raise ValueError('Expected the existing short-lived upload ticket (not your password)')
    if key is not None and not re.fullmatch('[a-f0-9]{64}',key): raise ValueError('Expected exact queued-score job key')
    headers={'Authorization':'Bearer '+upload,'Content-Type':'application/json'}
    if key: headers['X-Score-Job-Key']=key
    req=urllib.request.Request(origin(site)+('/queue-publish' if key else '/pieces'),data=raw,headers=headers,method='POST')
    # No redirects or certificate bypass; never print request headers or secrets.
    opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    try:
        with opener.open(req,timeout=60) as response:
            if response.status!=201: raise RuntimeError('Unexpected publication response; inspect Site')
            result=json.loads(response.read(65536))
    except (urllib.error.URLError,TimeoutError) as e:
        status=getattr(e,'code',None)
        raise RuntimeError(f'Publication did not return a confirmed success (HTTP {status or "unknown"}); inspect library and queue before retry') from None
    if result.get('ok') is not True or key and (result.get('sha256')!=receipt['source_sha256'] or result.get('payload_sha256')!=receipt['payload_sha256']): raise RuntimeError('Publication result not confirmed; inspect Site')
    return result


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__); p.add_argument('--payload',type=Path,required=True); p.add_argument('--receipt',type=Path,required=True); p.add_argument('--site'); p.add_argument('--queued',action='store_true'); p.add_argument('--publish',action='store_true'); a=p.parse_args()
    raw,r=checked(a.payload,a.receipt)
    if not a.publish:
        print('Local validation passed. Nothing sent.'); raise SystemExit(0)
    if not a.site: p.error('--site is required for publication')
    print('Destination:',origin(a.site),'source:',r['source_sha256'],'payload:',r['payload_sha256'])
    if input('Confirm you checked permissions, audio/score alignment and no duplicate in the live or static library. Type PUBLISH: ')!='PUBLISH': raise SystemExit('Not published')
    upload=getpass.getpass('Short-lived upload ticket: '); key=getpass.getpass('Exact score job key: ') if a.queued else None
    result=submit(a.site,raw,r,upload,key); print('Server confirmed publication:',result.get('sha256',r['source_sha256']))
