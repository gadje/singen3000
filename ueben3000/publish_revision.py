"""Private revision publisher: retain previous player until exact candidate is verified.
Caller supplies source-bound prior package, stable revision identity and approved
split package. Explicit rollback is a separate operation, never a blind retry.
"""
import json,os,urllib.request,urllib.error,ssl
from pathlib import Path
from publish_split import checked,origin,HEX,NoRedirect

class RevisionPublisher:
    def __init__(self,site,secret,*,platform_token=None,local=False):
        if not HEX.fullmatch(secret):raise ValueError('Dedicated revision credential required')
        if not local and origin(site)!=origin(os.environ.get('UEBEN_PUBLISH_ORIGIN','')):raise ValueError('Only configured rehearsal backend authorized')
        self.base=origin(site,local)+'/revision-publish';self.secret=secret;self.platform_token=platform_token
        self.opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    def send(self,action,source,previous,candidate,revision,body=None,ct='application/json',part=None):
        if not all(HEX.fullmatch(x) for x in (source,previous,candidate,revision)) or previous==candidate:raise ValueError('Exact revision scope required')
        url=self.base+'?action='+action+('' if part is None else '&part='+str(part))
        headers={'User-Agent':'Ueben3000Revision/1.0','Accept':'application/json','Authorization':'Bearer '+self.secret,'X-Source-SHA256':source,'X-Previous-Package':previous,'X-Package-SHA256':candidate,'X-Refresh-Revision':revision,'Content-Type':ct}
        if self.platform_token:headers['OAI-Sites-Authorization']='Bearer '+self.platform_token
        try:
            with self.opener.open(urllib.request.Request(url,data=body,headers=headers,method='GET' if body is None else 'POST'),timeout=90) as r:
                if r.geturl()!=url:raise ValueError('Unexpected redirect')
                raw=r.read(65537)
                if len(raw)>65536:raise ValueError('Oversized revision receipt')
        except urllib.error.HTTPError as e:
            if action=='status' and e.code==404:return None
            raise RuntimeError(f'Revision {action} HTTP {e.code}; reconcile exact revision') from None
        result=json.loads(raw)
        if result.get('ok') is not True:raise ValueError('Missing revision success receipt')
        if action!='audio' and any(result.get(k)!=v for k,v in {'source':source,'previous':previous,'candidate':candidate,'revision':revision}.items()):raise ValueError('Revision receipt scope differs')
        return result
    def submit(self,directory,previous,revision):
        directory=Path(directory);raw,r=checked(directory);s,c=r['source_sha256'],r['payload_sha256']
        def call(action,body=None,ct='application/json',part=None):return self.send(action,s,previous,c,revision,body,ct,part)
        status=call('status')
        if status and status['state']=='rolled_back':raise ValueError('Previously rolled back revision cannot be replayed')
        if status is None or status['state']=='staging':
            if call('begin',raw)['state']!='staging':raise RuntimeError('Revision not staged')
            for d in r['audio']:
                i=d['part'];result=call('audio',(directory/f'part-{i}.mp3').read_bytes(),'audio/mpeg',i)
                if result.get('part')!=i or result.get('sha256')!=d['sha256']:raise ValueError('Stem receipt mismatch')
        elif status['state']!='published':raise RuntimeError('Unexpected revision state')
        result=call('finalize',b'') # independently confirms current generation even on retry
        if result['state']!='published':raise RuntimeError('Revision not current')
        return result
    def rollback(self,source,previous,candidate,revision):
        result=self.send('rollback',source,previous,candidate,revision,b'')
        if result['state']!='rolled_back':raise RuntimeError('Rollback not verified')
        return result
