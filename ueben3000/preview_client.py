"""Private exact candidate upload/readback, explicitly separate from production publication."""
import hashlib,hmac,json,os,re,ssl,tempfile,time,urllib.request,urllib.error
from pathlib import Path
from publish_split import checked,origin,HEX,NoRedirect,sha,STEM_MAX,LIMIT
from pipeline import require,digest
from pipeline_intake import encoded
from pipeline_notation import dependency,receipt,hold

class PreviewClient:
    def __init__(self,site,write_secret,read_secret,*,platform_token=None,local=False):
        require(HEX.fullmatch(write_secret) and HEX.fullmatch(read_secret) and write_secret!=read_secret,'Isolated preview roles required')
        self.site=origin(site,local);self.write=write_secret;self.read=read_secret;self.platform_token=platform_token
        if not local:require(self.site==origin(os.environ.get('UEBEN_PREVIEW_ORIGIN','')),'Preview origin is not configured')
        self.opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    def ticket(self,source,package,seconds=300):
        require(HEX.fullmatch(source) and HEX.fullmatch(package) and 1<=seconds<=600,'Invalid ticket scope')
        expiry=str(int(time.time()*1000)+seconds*1000)
        return expiry+'.'+hmac.new(self.read.encode(),('preview-v1:'+source+':'+package+':'+expiry).encode(),hashlib.sha256).hexdigest()
    def request(self,action,source,package,body=None,ct='application/json',part=None,auth=None,limit=65536):
        require(HEX.fullmatch(source) and HEX.fullmatch(package),'Invalid candidate identity')
        url=self.site+'/preview-data?action='+action+('' if part is None else '&part='+str(part))
        headers={'User-Agent':'Ueben3000Preview/1.0','X-Source-SHA256':source,'X-Package-SHA256':package,'Content-Type':ct}
        if auth is None:headers['Authorization']='Bearer '+self.write
        elif auth:headers['Authorization']='Bearer '+auth
        if self.platform_token:headers['OAI-Sites-Authorization']='Bearer '+self.platform_token
        req=urllib.request.Request(url,data=body,headers=headers,method='GET' if body is None else 'POST')
        try:
            with self.opener.open(req,timeout=90) as r:
                require(r.geturl()==url,'Preview redirect prohibited');data=r.read(limit+1);require(len(data)<=limit,'Oversized preview response')
                return data
        except urllib.error.HTTPError as e:raise RuntimeError('Preview '+action+' HTTP '+str(e.code)) from None
    def upload(self,directory):
        directory=Path(directory);raw,r=checked(directory,private_preview=True);s,p=r['source_sha256'],r['payload_sha256']
        def call(a,b=None,ct='application/json',part=None):return json.loads(self.request(a,s,p,b,ct,part))
        def scope(d,state):require(d=={'ok':True,'state':state,'source':s,'package':p},'Preview receipt scope differs')
        state=call('status');require(state.get('state') in ('missing','staging','ready'),'Unknown preview state');scope(state,state['state'])
        if state['state']!='ready':
            scope(call('begin',raw),'staging')
            for d in r['audio']:
                result=call('audio',(directory/f"part-{d['part']}.mp3").read_bytes(),'audio/mpeg',d['part'])
                require(result=={'ok':True,'part':d['part'],'sha256':d['sha256']},'Stem receipt differs')
            scope(call('finalize',b''),'ready')
        state=call('status');scope(state,'ready');return state
    def verify(self,directory):
        raw,r=checked(Path(directory),private_preview=True);s,p=r['source_sha256'],r['payload_sha256']
        # The write service role, absent auth and another-package read token
        # must not provide access to private preview assets.
        for auth in ('',self.write,self.ticket(s,'0'*64 if p!='0'*64 else '1'*64)):
            try:self.request('manifest',s,p,auth=auth,limit=LIMIT)
            except RuntimeError as e:require(str(e).endswith('HTTP 401'),'Unexpected access denial')
            else:raise ValueError('Preview access isolation failed')
        token=self.ticket(s,p);actual=self.request('manifest',s,p,auth=token,limit=LIMIT)
        require(actual==raw and sha(actual)==p,'Preview manifest changed')
        for d in r['audio']:
            actual=self.request('stem',s,p,part=d['part'],auth=token,limit=STEM_MAX)
            require(len(actual)==d['bytes'] and sha(actual)==d['sha256'],'Preview stem changed')
        return {'format':'ueben-preview-readback-1','origin':self.site,'source':s,'package':p,'audio':r['audio'],'access_isolated':True}

def materialize(p,job,dest,*,private_preview=False):
    a=dependency(p,job,'package');require(a['format']=='ueben-pipeline-package-1','Missing verified package')
    dest=Path(dest);dest.mkdir(mode=0o700)
    for name,h in a['assets'].items():
        require(re.fullmatch(r'(manifest|receipt)\.json|part-\d{1,2}\.mp3',name),'Unexpected package asset')
        (dest/name).write_bytes(p.artifact(h).read_bytes())
    raw,r=checked(dest,private_preview=private_preview);require(r['source_sha256']==a['source_sha'],'Package source differs');return a,r

def stage_player(p,claim,client,playback_probe,*,reconciled=False):
    """Actual readback and browser-control test. The browser test is an
    independently executed trusted acceptance adapter, not a supplied flag."""
    require(claim['stage']=='stage_player','Wrong preview claim')
    p.owned(claim['job'],'stage_player',claim['token'],reconcile=reconciled)
    with tempfile.TemporaryDirectory(dir=p.root) as tmp:
        dest=Path(tmp)/'candidate';a,r=materialize(p,claim['job'],dest,private_preview=True)
        client.upload(dest);observed=client.verify(dest)
        # Probe must run against this exact authenticated URL/candidate.
        controls=playback_probe(client,r,dest)
        require(set(controls)=={'format','origin','source','package','controls'} and controls['format']=='ueben-preview-controls-1' and controls['origin']==observed['origin'] and controls['source']==observed['source'] and controls['package']==observed['package'] and controls['controls']=={k:True for k in ('decode_all_stems','play_pause','seek','loop','tempo','mixer','metronome','lock')},'Preview controls did not pass actual acceptance')
        result=p.put_artifact(encoded({'format':'ueben-pipeline-stage-player-1','package_sha':digest(a),'readback':observed,'controls':controls}))
        if reconciled:
            from pipeline import GATES
            p.complete(claim['job'],'stage_player',claim['token'],{'job':claim['job'],'stage':'stage_player','input_sha':claim['input_sha'],'artifact_sha':result,'checks':{k:True for k in GATES['stage_player']}},reconciled=True)
        else:receipt(p,claim,result)
        return result
