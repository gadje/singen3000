/** Owner-private read-only operator manifest transport. It is not a permission
 * issuer: only an externally locked exact manifest configured by the operator
 * is returned to the already scoped private worker role. No queue/source data. */
import {role} from './review-relay.js';
import {HEX,sha} from './split-storage.js';
import {httpsOrigin} from './hosted-policy.js';
const enc=new TextEncoder();
const fields=['deployment_sha','format','plan','plan_sha','prior_cost_sha','prior_scope_sha','receipt_locks','receipts'].sort().join(',');
export async function rolloutActivation(req,env){
 const h={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex'};
 const fail=s=>new Response(null,{status:s,headers:h});
 const u=new URL(req.url);
 if(req.method!=='GET'||u.pathname!=='/worker-rollout-activation'||u.search||req.headers.has('origin')||u.origin!==httpsOrigin(env.UEBEN_RECOVERY_ORIGIN)||await role(req,env)!=='worker')return fail(403);
 if(env.UEBEN_PRODUCTION_MANIFEST_READY!=='1')return fail(404);
 const first=env.UEBEN_PRODUCTION_ACTIVATION_1,second=env.UEBEN_PRODUCTION_ACTIVATION_2,lock=env.UEBEN_PRODUCTION_ACTIVATION_SHA;
 // Sites text bindings are limited to approximately 5 kB each. Two fixed
 // private fragments reconstruct the same independently locked manifest.
 if(typeof first!=='string'||typeof second!=='string'||!first||!second||enc.encode(first).length>4800||enc.encode(second).length>4800)return fail(409);
 const raw=first+second;
 if(!HEX.test(lock||'')||await sha(enc.encode(raw))!==lock)return fail(409);
 try{const a=JSON.parse(raw);if(!a||typeof a!=='object'||Array.isArray(a)||Object.keys(a).sort().join(',')!==fields||a.format!=='ueben-production-activation-1'||!HEX.test(a.plan_sha||'')||!HEX.test(a.deployment_sha||'')||a.plan?.mode!=='production_candidate')return fail(409)}catch{return fail(409)}
 return new Response(raw,{headers:{...h,'Content-Type':'application/json','X-Activation-SHA256':lock}});
}
/** Budget revisions are a private operator policy, independent of the member
 * site activation. The existing worker role may read only the locked decision. */
export async function budgetPolicy(req,env){
 const h={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex'};
 const fail=s=>new Response(null,{status:s,headers:h}),u=new URL(req.url);
 if(req.method!=='GET'||u.pathname!=='/worker-budget-policy'||u.search||req.headers.has('origin')||u.origin!==httpsOrigin(env.UEBEN_RECOVERY_ORIGIN)||await role(req,env)!=='worker')return fail(403);
 if(env.UEBEN_BUDGET_POLICY_READY!=='1')return fail(404);
 const raw=env.UEBEN_BUDGET_POLICY_MANIFEST,lock=env.UEBEN_BUDGET_POLICY_SHA;
 if(typeof raw!=='string'||enc.encode(raw).length>4096||!HEX.test(lock||'')||await sha(enc.encode(raw))!==lock)return fail(409);
 try{const p=JSON.parse(raw);if(!p||typeof p!=='object'||Array.isArray(p)||p.format!=='ueben-budget-policy-1'||!HEX.test(p.approval_sha||'')||!HEX.test(p.base_plan_sha||'')||!HEX.test(p.deployment_sha||''))return fail(409)}catch{return fail(409)}
 return new Response(raw,{headers:{...h,'Content-Type':'application/json','X-Budget-Policy-SHA256':lock}});
}
