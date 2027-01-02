/** Code-only simulator: exact HTTPS origin request locally dispatched to
 * Miniflare, fake secrets and fake cutover proof, no actual network/deploy.
 * Real configuration must independently lock real receipts.
 */
import {test} from 'node:test';import assert from 'node:assert/strict';
import {generateKeyPairSync,createHash,randomBytes} from 'node:crypto';
import {Miniflare} from 'miniflare';
import {fileURLToPath} from 'node:url';
import {hostedPolicy,trustedCloudflareClient} from '../worker/hosted-policy.js';
import {hostedRoutes} from '../worker/hosted-routes.js';
import {memberApi,MEMBER_DDL} from '../worker/member-api.js';import {VISIBILITY_DDL} from '../worker/member-visibility.js';import {SLOT_DDL} from '../worker/revision-publish.js';import {REVIEW_DDL} from '../worker/review-relay.js';import {RECOVERY_DDL} from '../worker/review-recovery.js';
const front='https://singen3000.com', back='https://singen3000.stirringjade16.chatgpt.site';
const hex=()=>randomBytes(32).toString('hex'),hash=x=>createHash('sha256').update(x).digest('hex');
const owner=generateKeyPairSync('ed25519').publicKey.export({type:'spki',format:'der'});
const deploy=hex();
const env={UEBEN_MEMBER_FRONTEND_ORIGIN:front,UEBEN_MEMBER_API_ORIGIN:back,UEBEN_HOSTED_ROUTES_ENABLED:'1',UEBEN_HOSTED_PLATFORM:'cloudflare-sites',UEBEN_MEMBER_API_MODE:'hosted',UEBEN_MEMBER_STABLE_SLOT:'1',UEBEN_MEMBER_VISIBILITY_MODE:'hosted',UEBEN_RECOVERY_MODE:'hosted',UEBEN_REVISION_ENABLED:'1',UEBEN_HOSTED_DEPLOYMENT_SHA:deploy,UEBEN_HOSTED_CUTOVER_SHA:hex(),UEBEN_RECOVERY_DEPLOYMENT_SHA:deploy,UEBEN_RECOVERY_OWNER_SHA:hash(owner),UEBEN_RECOVERY_OWNER_SPKI:owner.toString('base64'),UEBEN_MEMBER_RATE_KEY:hex(),UEBEN_UPLOAD_INTAKE_SECRET:hex(),UEBEN_MEMBER_APPROVAL_SECRET:hex(),UEBEN_REVIEW_WORKER_SECRET:hex(),UEBEN_REVIEW_DOT_SECRET:hex(),CHOIR_ACCESS:'fake choir password',CHOIR_UPLOAD:'fake upload password',CHOIR_UNWRAP:hex(),UEBEN_MEMBER_TTL_MS:'600000',UEBEN_MEMBER_RATE_LIMIT:'2'};
const fakeStorage={DB:{},BUCKET:{}};const direct=(path,headers={},method='GET',body)=>new Request(back+path,{method,headers,body});
test('inactive, malformed, missing, crossed or placeholder deployment config fails closed',async()=>{
 const good={...env,...fakeStorage},r=direct('/v1/catalogue',{Origin:front});
 assert.ok(hostedPolicy(r,good));
 for(const changed of [{UEBEN_HOSTED_ROUTES_ENABLED:'0'},{UEBEN_HOSTED_PLATFORM:'wrong'},{UEBEN_MEMBER_API_MODE:'synthetic-local'},{UEBEN_MEMBER_STABLE_SLOT:'0'},{UEBEN_REVISION_ENABLED:'0'},{UEBEN_HOSTED_CUTOVER_SHA:undefined},{UEBEN_RECOVERY_DEPLOYMENT_SHA:hex()},{UEBEN_MEMBER_FRONTEND_ORIGIN:'https://example.com'},{UEBEN_MEMBER_FRONTEND_ORIGIN:front+'/'},{UEBEN_MEMBER_API_ORIGIN:front},{UEBEN_MEMBER_API_ORIGIN:'https://other.invalid'},{UEBEN_UPLOAD_INTAKE_SECRET:env.UEBEN_MEMBER_APPROVAL_SECRET},{CHOIR_UPLOAD:env.CHOIR_ACCESS},{UEBEN_RECOVERY_MODE:'synthetic-local'}]){
  assert.equal((await hostedRoutes(r,{...good,...changed})).status,403);
 }
 assert.equal(await hostedRoutes(direct('/library'),good),null);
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
