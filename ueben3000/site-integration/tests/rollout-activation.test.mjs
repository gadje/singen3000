import {test} from 'node:test';import assert from 'node:assert/strict';import {createHash,randomBytes} from 'node:crypto';
import {rolloutActivation} from '../worker/rollout-activation.js';
const hex=()=>randomBytes(32).toString('hex'),hash=x=>createHash('sha256').update(x).digest('hex'),origin='https://ueben3000-publish-staging.stirringjade16.chatgpt.site';
const manifest={deployment_sha:hex(),format:'ueben-production-activation-1',plan:{mode:'production_candidate'},plan_sha:hex(),prior_cost_sha:hex(),prior_scope_sha:hex(),receipt_locks:{},receipts:{}};const raw=JSON.stringify(manifest);
const env={UEBEN_RECOVERY_ORIGIN:origin,UEBEN_REVIEW_WORKER_SECRET:hex(),UEBEN_REVIEW_DOT_SECRET:hex(),UEBEN_PRODUCTION_MANIFEST_READY:'1',UEBEN_PRODUCTION_ACTIVATION:raw,UEBEN_PRODUCTION_ACTIVATION_SHA:hash(raw)};
const call=(e=env,opt={})=>rolloutActivation(new Request(origin+'/worker-rollout-activation',{headers:{authorization:'Bearer '+e.UEBEN_REVIEW_WORKER_SECRET,...opt.headers},...opt,headers:{authorization:'Bearer '+e.UEBEN_REVIEW_WORKER_SECRET,...opt.headers}}),e);
test('exact private worker transport requires immutable manifest lock',async()=>{let r=await call();assert.equal(r.status,200);assert.equal(r.headers.get('x-activation-sha256'),hash(raw));assert.equal(await r.text(),raw);assert.equal(r.headers.get('cache-control'),'private, no-store');
 assert.equal((await call({...env,UEBEN_PRODUCTION_MANIFEST_READY:'0'})).status,404);assert.equal((await call({...env,UEBEN_PRODUCTION_ACTIVATION:raw+' '})).status,409);
 assert.equal((await call(env,{headers:{authorization:'Bearer '+env.UEBEN_REVIEW_DOT_SECRET}})).status,403);assert.equal((await call(env,{headers:{origin:'https://singen3000.com'}})).status,403);assert.equal((await call(env,{method:'POST'})).status,403);});
