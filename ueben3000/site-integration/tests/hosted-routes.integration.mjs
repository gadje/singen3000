/** Code-only simulator: exact HTTPS origin request locally dispatched to
 * Miniflare, fake secrets and fake cutover proof, no actual network/deploy.
 * Real configuration must independently lock real receipts.
 */
import {test} from 'node:test';import assert from 'node:assert/strict';
import {generateKeyPairSync,createHash,createHmac,randomBytes} from 'node:crypto';
import {Miniflare} from 'miniflare';
import {fileURLToPath} from 'node:url';
import {manifestPath,stemPath} from '../worker/split-storage.js';
import {hostedPolicy,trustedCloudflareClient} from '../worker/hosted-policy.js';
import {hostedRoutes} from '../worker/hosted-routes.js';
import {memberApi,MEMBER_DDL} from '../worker/member-api.js';import {VISIBILITY_DDL} from '../worker/member-visibility.js';import {SLOT_DDL} from '../worker/revision-publish.js';import {REVIEW_DDL} from '../worker/review-relay.js';import {RECOVERY_DDL} from '../worker/review-recovery.js';
const front='https://singen3000.com', back='https://singen3000.stirringjade16.chatgpt.site';
const hex=()=>randomBytes(32).toString('hex'),hash=x=>createHash('sha256').update(x).digest('hex');
const owner=generateKeyPairSync('ed25519').publicKey.export({type:'spki',format:'der'});
const deploy=hex();
const env={UEBEN_MEMBER_FRONTEND_ORIGIN:front,UEBEN_MEMBER_API_ORIGIN:back,UEBEN_HOSTED_ROUTES_ENABLED:'1',UEBEN_HOSTED_PLATFORM:'cloudflare-sites',UEBEN_MEMBER_API_MODE:'hosted',UEBEN_MEMBER_STABLE_SLOT:'1',UEBEN_MEMBER_VISIBILITY_MODE:'hosted',UEBEN_RECOVERY_MODE:'hosted',UEBEN_RECOVERY_ENABLED:'1',UEBEN_RECOVERY_ORIGIN:back,UEBEN_REVISION_ENABLED:'1',UEBEN_HOSTED_DEPLOYMENT_SHA:deploy,UEBEN_HOSTED_CUTOVER_SHA:hex(),UEBEN_RECOVERY_DEPLOYMENT_SHA:deploy,UEBEN_RECOVERY_OWNER_SHA:hash(owner),UEBEN_RECOVERY_OWNER_SPKI:owner.toString('base64'),UEBEN_MEMBER_RATE_KEY:hex(),UEBEN_UPLOAD_INTAKE_SECRET:hex(),UEBEN_MEMBER_APPROVAL_SECRET:hex(),UEBEN_MEMBER_READBACK_SECRET:hex(),UEBEN_PUBLISH_SECRET:hex(),UEBEN_REVISION_SECRET:hex(),UEBEN_SOURCE_REGISTER_SECRET:hex(),UEBEN_REVIEW_WORKER_SECRET:hex(),UEBEN_REVIEW_DOT_SECRET:hex(),CHOIR_ACCESS:'fake choir password',CHOIR_UPLOAD:'fake upload password',CHOIR_UNWRAP:hex(),UEBEN_MEMBER_TTL_MS:'600000',UEBEN_MEMBER_RATE_LIMIT:'2'};
const fakeStorage={DB:{},BUCKET:{}};const direct=(path,headers={},method='GET',body)=>new Request(back+path,{method,headers,body});
test('inactive, malformed, missing, crossed or placeholder deployment config fails closed',async()=>{
 const good={...env,...fakeStorage},r=direct('/v1/catalogue',{Origin:front});
 assert.ok(hostedPolicy(r,good));
 for(const changed of [{UEBEN_HOSTED_ROUTES_ENABLED:'0'},{UEBEN_HOSTED_PLATFORM:'wrong'},{UEBEN_MEMBER_API_MODE:'synthetic-local'},{UEBEN_MEMBER_STABLE_SLOT:'0'},{UEBEN_REVISION_ENABLED:'0'},{UEBEN_HOSTED_CUTOVER_SHA:undefined},{UEBEN_MEMBER_FRONTEND_ORIGIN:'https://example.com'},{UEBEN_MEMBER_FRONTEND_ORIGIN:front+'/'},{UEBEN_MEMBER_API_ORIGIN:front},{UEBEN_MEMBER_API_ORIGIN:'https://other.invalid'},{UEBEN_UPLOAD_INTAKE_SECRET:env.UEBEN_MEMBER_APPROVAL_SECRET},{CHOIR_UPLOAD:env.CHOIR_ACCESS}]){
  assert.equal((await hostedRoutes(r,{...good,...changed})).status,403);
 }
 assert.equal(await hostedRoutes(direct('/library'),good),null);
 const memberOnly={...good,UEBEN_RECOVERY_ENABLED:undefined,UEBEN_REVIEW_WORKER_SECRET:undefined,UEBEN_REVIEW_DOT_SECRET:undefined,UEBEN_RECOVERY_OWNER_SHA:undefined,UEBEN_RECOVERY_OWNER_SPKI:undefined};
 assert.ok(hostedPolicy(r,memberOnly));assert.equal((await hostedRoutes(direct('/review-recovery?action=latest&id='+'a'.repeat(64)),memberOnly)).status,403);
 const privateOnly={...good,UEBEN_HOSTED_ROUTES_ENABLED:undefined,UEBEN_MEMBER_RATE_KEY:undefined};assert.equal((await hostedRoutes(r,privateOnly)).status,403);
 assert.equal((await hostedRoutes(direct('/review-recovery?action=latest&id='+'a'.repeat(64),{Origin:front}),privateOnly)).status,403);
 assert.equal((await memberApi(r,good)).status,403);
 assert.equal((await hostedRoutes(new Request('https://elsewhere.com/v1/catalogue',{headers:{Origin:front}}),good)).status,403);
});
test('platform client requires trusted runtime metadata, no forwarded or identity header fallback',async()=>{
 const good={...env,...fakeStorage};
 const r=direct('/v1/session',{Origin:front,'CF-Connecting-IP':'203.0.113.1','X-Forwarded-For':'203.0.113.2','OAI-Authenticated-User-Id':'spoof','Content-Type':'application/json'},'POST','{"password":"fake choir password"}');
 assert.equal(trustedCloudflareClient(r),null);assert.equal((await hostedRoutes(r,good)).status,403);
 const verified={...good,UEBEN_HOSTED_INGRESS_MODE:'sites-edge-verified',UEBEN_HOSTED_INGRESS_SHA:hex(),UEBEN_HOSTED_INGRESS_DEPLOYMENT_SHA:deploy};
 assert.equal(trustedCloudflareClient(r,verified),'cf:203.0.113.1');
 assert.equal(trustedCloudflareClient(r,{...verified,UEBEN_HOSTED_INGRESS_SHA:undefined}),null);
 assert.equal(trustedCloudflareClient(r,{...verified,UEBEN_HOSTED_INGRESS_DEPLOYMENT_SHA:hex()}),null);
 assert.equal(trustedCloudflareClient(r,{...verified,UEBEN_HOSTED_PLATFORM:'wrong'}),null);
 Object.defineProperty(r,'cf',{value:{colo:'BER'}});assert.equal(trustedCloudflareClient(r),'cf:203.0.113.1');
 for(const ip of ['203.0.113.256','01.1.1.1','203.0.113.1, 203.0.113.2','not-an-ip','1:2:3']){
  const q=direct('/v1/session',{'cf-connecting-ip':ip});Object.defineProperty(q,'cf',{value:{colo:'BER'}});assert.equal(trustedCloudflareClient(q),null);
 }
 const v6=direct('/v1/session',{'cf-connecting-ip':'2001:0DB8:0:0:0:0:0:1'});Object.defineProperty(v6,'cf',{value:{colo:'BER'}});assert.equal(trustedCloudflareClient(v6),'cf:[2001:db8::1]');
});
test('real local D1/R2 route simulation: exact CORS, per-client rate, separated roles, revocation, guarded recovery',async()=>{
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./hosted-routes-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'hosted-test-db'},r2Buckets:{BUCKET:'hosted-test-bucket'},bindings:env});
 try{
 const db=await mf.getD1Database('DB');for(const sql of [...MEMBER_DDL,...VISIBILITY_DDL,SLOT_DDL,REVIEW_DDL,RECOVERY_DDL])await db.prepare(sql).run();await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY, name TEXT, created INTEGER, status TEXT, note TEXT, job_key TEXT)').run();
 const call=(path,opt={})=>mf.dispatchFetch(back+path,{...opt,headers:{Origin:front,...opt.headers}});
 let pre=await call('/v1/session',{method:'OPTIONS',headers:{'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type'}});assert.equal(pre.status,204);assert.equal(pre.headers.get('access-control-allow-origin'),front);
 assert.equal((await call('/v1/session',{method:'OPTIONS',headers:{Origin:'https://attacker.com','Access-Control-Request-Method':'POST'}})).status,403);
 const login=async(pass,ip)=>call('/v1/session',{method:'POST',cf:{colo:'BER'},headers:{'Content-Type':'application/json','CF-Connecting-IP':ip},body:JSON.stringify({password:pass})});
 // Miniflare simulates trusted edge metadata. The deployed ingress must verify it independently.
 assert.equal((await login('wrong','203.0.113.5')).status,401);assert.equal((await login('wrong','203.0.113.5')).status,401);assert.equal((await login(env.CHOIR_ACCESS,'203.0.113.5')).status,429);
 let loginRes=await login(env.CHOIR_ACCESS,'203.0.113.6');assert.equal(loginRes.status,200);const s=await loginRes.json();assert.equal(s.upload,null);
 assert.equal((await call('/v1/catalogue',{headers:{Authorization:'Bearer '+s.listen}})).status,200);
 assert.equal((await call('/v1/upload-queue',{headers:{Authorization:'Bearer '+s.listen}})).status,403);
 assert.equal((await call('/worker-upload-intake?action=list',{headers:{Authorization:'Bearer '+env.UEBEN_UPLOAD_INTAKE_SECRET}})).status,403);
 let mu=await mf.dispatchFetch(back+'/worker-upload-intake?action=list',{headers:{Authorization:'Bearer '+env.UEBEN_UPLOAD_INTAKE_SECRET}});assert.equal(mu.status,200);assert.deepEqual((await mu.json()).uploads,[]);
 const a=await (await login(env.CHOIR_UPLOAD,'203.0.113.7')).json();assert.ok(a.upload&&a.listen!==a.upload);
 assert.equal((await call('/v1/logout',{method:'POST',headers:{Authorization:'Bearer '+a.listen}})).status,204);
 assert.equal((await call('/v1/upload-queue',{headers:{Authorization:'Bearer '+a.upload}})).status,403);
 assert.equal((await mf.dispatchFetch(back+'/review-recovery?action=latest&id='+'a'.repeat(64),{headers:{Authorization:'Bearer '+env.UEBEN_REVIEW_DOT_SECRET}})).status,409);
 assert.equal((await mf.dispatchFetch(back+'/member-visibility?action=status&source='+'b'.repeat(64),{headers:{Authorization:'Bearer '+env.UEBEN_MEMBER_APPROVAL_SECRET}})).status,404);
 }finally{await mf.dispose()}
});
test('service readback token is short-lived, exact source/package/proof scoped and independently revoked',async()=>{
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./hosted-routes-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'readback-exact-db'},r2Buckets:{BUCKET:'readback-exact-bucket'},bindings:env});
 try{
 const db=await mf.getD1Database('DB'),bucket=await mf.getR2Bucket('BUCKET');
 for(const sql of [...MEMBER_DDL,...VISIBILITY_DDL,SLOT_DDL,REVIEW_DDL,RECOVERY_DDL])await db.prepare(sql).run();await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY, name TEXT, created INTEGER, status TEXT, note TEXT, job_key TEXT)').run();
 const data=Buffer.concat([Buffer.from('ID3'),Buffer.alloc(100,65)]);const source=hash('readback original opaque technical fixture'),other=hash('readback different opaque technical fixture');
 async function seed(id,title){
  const metadata={format:'Singen3000-1',sha256:id,title,composer:'Synthetic technical fixture',bpm:60,voices:['S'],starts:[0,1],printedBars:[1],music:[[0,1,0,[69]]],marks:[[1,.8],[2,.8]],scores:[['iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf5kAAAAASUVORK5CYII=',[0,1]]]};const raw=Buffer.from(JSON.stringify({format:'UEBEN-SPLIT-1',metadata,audio:[{part:0,bytes:data.length,sha256:hash(data)}]})),packageHash=hash(raw);
  await bucket.put(manifestPath(id,packageHash),raw);await bucket.put(stemPath(id,packageHash,0),data);await bucket.put('players/'+id,raw,{customMetadata:{storage:'split-v1',packageHash}});
  await db.prepare("INSERT OR IGNORE INTO score_queue VALUES(?,?,0,'Published',NULL,NULL)").bind(id,'original technical fixture.pdf').run();return packageHash;
 }
 const call=(path,opt={})=>mf.dispatchFetch(back+path,opt);
 const current=await seed(source,'Technical origin'),different=await seed(other,'Technical other');
 const exp=Date.now()+60000,legacyToken=exp+'.'+createHmac('sha256',env.CHOIR_UNWRAP).update('listen:'+exp).digest('hex');
 const oldMember=async()=>call('/pieces?id='+source,{headers:{Authorization:'Bearer '+legacyToken}});
 const candidate=(p,token=env.UEBEN_PUBLISH_SECRET)=>call('/worker-publication-readback?source='+source+'&package='+p,{headers:token?{Authorization:'Bearer '+token}:{}});
 assert.equal((await oldMember()).status,404);
 assert.equal((await candidate(current,null)).status,401);assert.equal((await candidate(current,env.UEBEN_MEMBER_APPROVAL_SECRET)).status,401);assert.equal((await candidate(current)).status,200);
 const approval=(id,p,previous=null)=>call('/member-visibility?action=approve',{method:'POST',headers:{Authorization:'Bearer '+env.UEBEN_MEMBER_APPROVAL_SECRET,'Content-Type':'application/json'},body:JSON.stringify({format:'ueben-member-visibility-proof-1',source:id,package:p,rights_sha:hex(),stage_player_sha:hex(),publication_sha:hex(),readback_sha:hex(),origin:back,previous_proof:previous,distribution_permission:true})});
 const a=await (await approval(source,current)).json(),b=await (await approval(other,different)).json();assert.ok(a.proof_sha&&b.proof_sha);assert.equal((await (await oldMember()).json()).title,'Technical origin');
 const scope={source,package:current,proof_sha:a.proof_sha};
 const mint=(secret,body,origin)=>call('/worker-member-readback',{method:'POST',headers:{Authorization:'Bearer '+secret,'Content-Type':'application/json',...(origin?{Origin:origin}:{})},body:JSON.stringify(body)});
 assert.equal((await mint(env.UEBEN_MEMBER_APPROVAL_SECRET,scope)).status,401);
 assert.equal((await mint(env.UEBEN_MEMBER_READBACK_SECRET,scope,front)).status,403);
 assert.equal((await mint(env.UEBEN_MEMBER_READBACK_SECRET,{...scope,package:different})).status,409);
 let res=await mint(env.UEBEN_MEMBER_READBACK_SECRET,scope);assert.equal(res.status,201);const cap=await res.json();assert.ok(cap.expiresAt>Date.now()&&cap.expiresAt<=Date.now()+120000);
 const req=(path,method='GET')=>call(path,{method,headers:{Origin:front,Authorization:'Bearer '+cap.listen}});
 assert.equal((await req('/v1/catalogue')).status,403);assert.equal((await req('/v1/upload-queue')).status,403);assert.equal((await req('/v1/piece?id='+other)).status,403);
 const own=await req('/v1/piece?id='+source);assert.equal(own.status,200);assert.equal(hash(Buffer.from((await own.json()).audio[0],'base64')),hash(data));
 const revised=await seed(source,'Technical revised');assert.equal((await (await oldMember()).json()).title,'Technical origin');assert.equal((await candidate(current)).status,409);assert.equal((await (await candidate(revised)).json()).title,'Technical revised');const n=await approval(source,revised,a.proof_sha);assert.equal(n.status,201);const nn=await n.json();assert.equal((await (await oldMember()).json()).title,'Technical revised');assert.equal((await req('/v1/piece?id='+source)).status,403);
 const newToken=await (await mint(env.UEBEN_MEMBER_READBACK_SECRET,{source,package:revised,proof_sha:nn.proof_sha})).json();assert.equal((await call('/v1/piece?id='+source,{headers:{Origin:front,Authorization:'Bearer '+newToken.listen}})).status,200);
 assert.equal((await req('/v1/logout','POST')).status,204);assert.equal((await req('/v1/piece?id='+source)).status,401);
 const revoked=await db.prepare('SELECT * FROM member_api_readback_scopes WHERE token_sha=?').bind(hash(cap.listen)).first();assert.equal(revoked,null);
 }finally{await mf.dispose()}
});
test('read-only machine preflight reports schema and owner pin without activating member or recovery routes',async()=>{
 const bindings={...env,UEBEN_HOSTED_ROUTES_ENABLED:'0',UEBEN_RECOVERY_ENABLED:'0',UEBEN_HOSTED_PREFLIGHT_ENABLED:'1',UEBEN_RECOVERY_PREFLIGHT_ENABLED:'1'};
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./hosted-routes-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'preflight-test-db'},r2Buckets:{BUCKET:'preflight-test-bucket'},bindings});
 try{
 const db=await mf.getD1Database('DB');const get=(p,h={})=>mf.dispatchFetch(back+p,{headers:h});const a={Authorization:'Bearer '+env.UEBEN_MEMBER_APPROVAL_SECRET},r={Authorization:'Bearer '+env.UEBEN_REVIEW_WORKER_SECRET};
 assert.equal((await get('/worker-hosted-preflight')).status,403);assert.equal((await get('/worker-hosted-preflight',{...a,Origin:front})).status,403);
 assert.equal((await get('/worker-hosted-preflight',r)).status,403);
 const before=await (await get('/worker-hosted-preflight',a)).json();assert.equal(before.routes_active,false);assert.equal(before.roles_distinct,true);assert.ok(Object.values(before.schema).every(x=>x===false));
 assert.equal((await db.prepare("SELECT COUNT(*) AS n FROM sqlite_master WHERE type='table' AND name='member_api_sessions'").first()).n,0);
 for(const sql of [...MEMBER_DDL,...VISIBILITY_DDL,SLOT_DDL,REVIEW_DDL,RECOVERY_DDL])await db.prepare(sql).run();await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY, name TEXT, created INTEGER, status TEXT, note TEXT, job_key TEXT)').run();
 const after=await (await get('/worker-hosted-preflight',a)).json();assert.ok(Object.values(after.schema).every(Boolean));assert.equal(after.routes_active,false);
 assert.equal((await get('/v1/catalogue',{Origin:front})).status,403);
 assert.equal((await get('/worker-recovery-preflight',a)).status,403);const rec=await (await get('/worker-recovery-preflight',r)).json();assert.equal(rec.owner_public_pin_ok,true);assert.equal(rec.recovery_active,false);assert.ok(Object.values(rec.schema).every(Boolean));
 }finally{await mf.dispose()}
});
