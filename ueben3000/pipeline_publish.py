"""Publication is disabled by default; exact preview is a prerequisite.

The configured destination must be explicitly enabled by an authorized
deployment operator. Staging and live origins/roles are separate. No stage
adapter or preview ticket grants permission to publish.
"""
import base64,json,os,tempfile,urllib.request,urllib.error,ssl
from pathlib import Path
from pipeline import require,digest,GATES,tx
from pipeline_intake import encoded,source_manifest
from pipeline_notation import dependency,receipt
from preview_client import materialize
from publish_split import checked,origin,HEX,NoRedirect,sha,submit,TOTAL_MAX,LIMIT
from publish_revision import RevisionPublisher
from source_register_client import register_for_publication
from hosted_services import verified_member

class LiveReader:
    def __init__(self,site,ticket_provider=None,*,platform_token=None,local=False,hosted_scope=None):
        self.site=origin(site,local);self.ticket_provider=ticket_provider;self.platform_token=platform_token;self.hosted_scope=hosted_scope
        if hosted_scope is not None:
            require(not local and ticket_provider is None,'Do not mix legacy member ticket with hosted machine readback')
            self.hosted_scope=verified_member(hosted_scope,self.site,'publish',hosted_scope.token('publish'))
        elif not local:require(self.site==origin(os.environ.get('UEBEN_PUBLISH_ORIGIN','')),'Unexpected readback origin')
        self.opener=urllib.request.build_opener(NoRedirect(),urllib.request.HTTPSHandler(context=ssl.create_default_context()))
    def read(self,s,token,package=None):
        require(HEX.fullmatch(s),'Invalid readback scope')
        if self.hosted_scope is not None:
            require(isinstance(package,str) and HEX.fullmatch(package),'Exact canonical candidate digest required')
            url=self.site+'/worker-publication-readback?source='+s+'&package='+package
        else:url=self.site+'/pieces?id='+s
        headers={'User-Agent':'Ueben3000Readback/1.0','Accept':'application/json'}
        if token:headers['Authorization']='Bearer '+token
        if self.platform_token:headers['OAI-Sites-Authorization']='Bearer '+self.platform_token
        try:
            with self.opener.open(urllib.request.Request(url,headers=headers),timeout=120) as r:
                require(r.geturl()==url,'Readback redirect denied')
                limit=LIMIT+((TOTAL_MAX+2)//3)*4+1024*1024;raw=r.read(limit+1);require(len(raw)<=limit,'Oversized player readback')
                return json.loads(raw)
        except urllib.error.HTTPError as e:raise RuntimeError('Member readback HTTP '+str(e.code)) from None
    def verify(self,directory):
        raw,r=checked(directory);s,package=r['source_sha256'],r['payload_sha256'];expected=json.loads(raw)
        try:self.read(s,'',package) if self.hosted_scope else self.read(s,'')
        except RuntimeError as e:require(str(e).endswith('HTTP 401'),'Unexpected denied member access')
        else:raise ValueError('Private member gate failed')
        token=self.hosted_scope.token('publish') if self.hosted_scope else self.ticket_provider()
        actual=self.read(s,token,package) if self.hosted_scope else self.read(s,token);audio=actual.pop('audio',None)
        require(actual==expected['metadata'] and isinstance(audio,list) and len(audio)==len(expected['audio']),'Published metadata and stem count differ')
        for d,b64 in zip(expected['audio'],audio,strict=True):
            b=base64.b64decode(b64,validate=True);require(len(b)==d['bytes'] and sha(b)==d['sha256'],'Published stem bytes differ')
        return {'format':'ueben-live-readback-1','origin':self.site,'source':s,'package':package,'audio':expected['audio'],'private_access':True}

class Publisher:
    def __init__(self,site,secret,registrar,reader,*,revision_client=None,enabled=False,local=False,platform_token=None):
        require(enabled is True,'Publication destination is not explicitly enabled')
        self.site=origin(site,local);self.secret=secret;self.registrar=registrar;self.reader=reader;self.revision_client=revision_client;self.local=local
        self.platform_token=platform_token
        require(reader.site==self.site and registrar.url==self.site+'/source-register','Publication role origins differ')
        if not local:require(self.site==origin(os.environ.get('UEBEN_PUBLISH_ORIGIN','')),'Publication origin is not configured')
        require(HEX.fullmatch(secret),'Missing publication role')
        if getattr(reader,'hosted_scope',None):verified_member(reader.hosted_scope,self.site,'publish',secret)

    def publish(self,p,claim,options,*,reconciled=False):
        require(claim['stage']=='publish','Wrong publication claim');p.owned(claim['job'],'publish',claim['token'],reconcile=reconciled)
        stage=dependency(p,claim['job'],'stage_player');rights=dependency(p,claim['job'],'rights')
        require(stage['format']=='ueben-pipeline-stage-player-1' and rights['distribution_permission'] is True,'Preview and independent distribution rights required')
        with tempfile.TemporaryDirectory(dir=p.root) as tmp:
            directory=Path(tmp)/'candidate';a,r=materialize(p,claim['job'],directory);source=r['source_sha256'];package=r['payload_sha256']
            require(stage['package_sha']==digest(a) and stage['readback']['source']==source and stage['readback']['package']==package and rights['source_sha']==source,'Preview did not verify exact package')
            # Production must have a separate, owner-private staging origin.
            require(stage['readback']['origin']!=self.site,'Preview and publication destinations must be separate')
            require(set(options)=={'format','source','package','destination','previous','filename'} and options['format']=='ueben-publication-target-1' and options['source']==source and options['package']==package and options['destination']==self.site,'Unverified publication target')
            previous=options['previous'];require(previous is None or HEX.fullmatch(previous) and previous!=package,'Invalid exact previous package')
            revision=digest({'job':claim['job'],'input':claim['input_sha'],'destination':self.site,'candidate':package,'previous':previous})
            intent={'format':'ueben-publication-intent-1','source':source,'package':package,'origin':self.site,'previous':previous,'revision':revision,'filename':options['filename']}
            h=p.put_artifact(encoded(intent));p.db.execute('CREATE TABLE IF NOT EXISTS publication_intents(job TEXT PRIMARY KEY,intent_sha TEXT NOT NULL)')
            with tx(p.db):
                p.owned(claim['job'],'publish',claim['token'],reconcile=reconciled)
                old=p.db.execute('SELECT intent_sha FROM publication_intents WHERE job=?',(claim['job'],)).fetchone()
                require(old is None or old['intent_sha']==h,'Existing publication intent differs; never switch target on retries')
                p.db.execute('INSERT OR IGNORE INTO publication_intents VALUES(?,?)',(claim['job'],h))
            if previous is None:
                key=register_for_publication(p,claim['job'],options['filename'],self.registrar)
                result=submit(directory,self.site,self.secret,key,self.local,platform_token=self.platform_token)
                require(result=={'ok':True,'state':'Published','sha256':source,'payload_sha256':package},'First publication receipt differs')
            else:
                require(self.revision_client is not None and self.revision_client.base==self.site+'/revision-publish','Exact revision role unavailable')
                result=self.revision_client.submit(directory,previous,revision)
                require(result=={'ok':True,'state':'published','source':source,'previous':previous,'candidate':package,'revision':revision},'Revision receipt differs')
            out=p.put_artifact(encoded({'format':'ueben-pipeline-publication-1','intent_sha':h,'package_sha':digest(a),'receipt':result}))
            p.complete(claim['job'],'publish',claim['token'],{'job':claim['job'],'stage':'publish','input_sha':claim['input_sha'],'artifact_sha':out,'checks':{k:True for k in GATES['publish']}},reconciled=reconciled)
            return out

    def live_verify(self,p,claim,*,reconciled=False):
        require(claim['stage']=='live_verify','Wrong live verification claim');p.owned(claim['job'],'live_verify',claim['token'],reconcile=reconciled)
        published=dependency(p,claim['job'],'publish');intent=json.loads(p.artifact(published['intent_sha']).read_text())
        require(intent['origin']==self.site,'Wrong published destination')
        with tempfile.TemporaryDirectory(dir=p.root) as tmp:
            directory=Path(tmp)/'candidate';a,r=materialize(p,claim['job'],directory)
            require(published['package_sha']==digest(a) and r['payload_sha256']==intent['package'],'Verification package differs')
            observed=self.reader.verify(directory)
            h=p.put_artifact(encoded({'format':'ueben-pipeline-live-verify-1','publication_sha':digest(published),'readback':observed}))
            p.complete(claim['job'],'live_verify',claim['token'],{'job':claim['job'],'stage':'live_verify','input_sha':claim['input_sha'],'artifact_sha':h,'checks':{k:True for k in GATES['live_verify']}},reconciled=reconciled)
            return h
