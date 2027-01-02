/** Proposed inactive hosted dispatch; existing member library routes remain
 * independently accessible until an explicitly verified cutover.
 */
import {publicationReadback} from './publication-readback.js';
import {hostedPreflight} from './hosted-preflight.js';
import {hostedPolicy,trustedCloudflareClient} from './hosted-policy.js';
import {memberApi,memberReadbackSession} from './member-api.js';
import {uploadIntake} from './member-upload.js';
import {memberVisibility} from './member-visibility.js';
import {reviewRecovery} from './review-recovery.js';
const browser=new Set(['/v1/session','/v1/logout','/v1/catalogue','/v1/piece','/v1/upload-queue','/v1/upload-score']);
const machine=new Set(['/worker-upload-intake','/member-visibility','/worker-member-readback','/worker-publication-readback']);
const denied=()=>new Response(null,{status:403,headers:{'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Vary':'Origin','Referrer-Policy':'no-referrer'}});
export async function hostedRoutes(request,env){
 const path=new URL(request.url).pathname;
 if(path==='/worker-hosted-preflight'||path==='/worker-recovery-preflight')return hostedPreflight(request,env);
 if(path==='/review-recovery')return reviewRecovery(request,env,{hosted:true});
 if(!browser.has(path)&&!machine.has(path))return null;
 const policy=hostedPolicy(request,env);if(!policy)return denied();
 if(browser.has(path)){
  // An exact origin is necessary, but it does not authenticate network clients.
  if(request.headers.get('origin')!==policy.front)return denied();
  const client=trustedCloudflareClient(request,env);
  if(path==='/v1/session'&&request.method==='POST'&&!client)return denied();
  return memberApi(request,env,{hosted:true,trustedClientId:client});
 }
 if(request.headers.has('origin'))return denied();
 if(path==='/worker-upload-intake')return uploadIntake(request,env,{hosted:true});
 if(path==='/member-visibility')return memberVisibility(request,env,{hosted:true});
 if(path==='/worker-member-readback')return memberReadbackSession(request,env,{hosted:true});
 if(path==='/worker-publication-readback')return publicationReadback(request,env,{hosted:true});
 return denied();
}
