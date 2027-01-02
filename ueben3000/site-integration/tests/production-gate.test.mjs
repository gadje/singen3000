/** Code-only route/legacy gate tests: no protected material or real keys. */
import {test} from 'node:test';import assert from 'node:assert/strict';
import {randomBytes} from 'node:crypto';
import {gate} from '../worker/production-gate.js';
import {ticket} from '../worker/queue.js';
const back='https://singen3000.stirringjade16.chatgpt.site',front='https://singen3000.com',hex=()=>randomBytes(32).toString('hex');
const env={UEBEN_MEMBER_FRONTEND_ORIGIN:front,UEBEN_MEMBER_API_ORIGIN:back,UEBEN_HOSTED_ROUTES_ENABLED:'1',UEBEN_HOSTED_PLATFORM:'cloudflare-sites',UEBEN_MEMBER_API_MODE:'hosted',UEBEN_MEMBER_STABLE_SLOT:'1',UEBEN_MEMBER_VISIBILITY_MODE:'hosted',UEBEN_REVISION_ENABLED:'1',UEBEN_HOSTED_DEPLOYMENT_SHA:hex(),UEBEN_HOSTED_CUTOVER_SHA:hex(),UEBEN_MEMBER_RATE_KEY:hex(),UEBEN_MEMBER_TTL_MS:'600000',UEBEN_MEMBER_RATE_LIMIT:'10',UEBEN_UPLOAD_INTAKE_SECRET:hex(),UEBEN_MEMBER_APPROVAL_SECRET:hex(),UEBEN_MEMBER_READBACK_SECRET:hex(),UEBEN_PUBLISH_SECRET:hex(),UEBEN_REVISION_SECRET:hex(),UEBEN_SOURCE_REGISTER_SECRET:hex(),CHOIR_ACCESS:'fixture member password',CHOIR_UPLOAD:'fixture upload password',CHOIR_UNWRAP:hex(),DB:{},BUCKET:{}};
const call=(path,e=env,opt={})=>gate(new Request(back+path,opt),e,{files:{'home.html':{},'library.html':{},'long-tones.html':{},'rhythm.html':{},'melody.html':{},'index.html':{}}},'protected gate fixture');
test('legacy static routes gated even if dynamic config invalid, old write route disabled',async()=>{
 for(const path of ['/','/library','/harmony','/rhythm','/melody','/requiescat']){let r=await call(path,{...env,UEBEN_HOSTED_ROUTES_ENABLED:'0'});assert.equal(r.status,200);assert.equal(await r.text(),'protected gate fixture');assert.equal(r.headers.get('cache-control'),'private, no-store');}
 assert.equal((await call('/unlock',env,{method:'POST',headers:{'content-type':'application/json'},body:'{"password":"wrong"}'})).status,401);
 const t=await ticket(env,'upload');assert.equal((await call('/pieces',env,{method:'POST',headers:{authorization:'Bearer '+t}})).status,405);
 assert.equal((await call('/score-job',env,{method:'POST',headers:{'x-action':'Published'}})).status,405);
 assert.equal((await call('/pieces',{...env,UEBEN_HOSTED_CUTOVER_SHA:undefined})).status,503);
 assert.equal((await call('/pieces')).status,401);
});
test('machine routes require exact live scope and do not accept browser origin or private routes',async()=>{
 for(const path of ['/source-register','/render-publish','/revision-publish']){
  assert.equal((await call(path,{...env,UEBEN_HOSTED_ROUTES_ENABLED:'0'})).status,403);
  assert.equal((await call(path,env,{headers:{origin:front}})).status,403);
  assert.equal((await call(path)).status,401);
 }
 for(const path of ['/review-recovery','/review-relay','/worker-recovery-preflight','/history-bootstrap','/queue-publish','/preview'])assert.equal((await call(path)).status,404);
 assert.equal((await call('/scores',env,{method:'POST'})).status,401);
 assert.equal((await call('/v1/session',env,{method:'OPTIONS',headers:{Origin:front,'Access-Control-Request-Method':'POST','Access-Control-Request-Headers':'content-type'}})).status,204);
 assert.equal((await call('/v1/session',env,{method:'OPTIONS',headers:{Origin:'https://wrong.com','Access-Control-Request-Method':'POST'}})).status,403);
});
