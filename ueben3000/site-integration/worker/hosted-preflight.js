/** Read-only, authenticated deployment preflight before any hosted route
 * activation. No source IDs, query results, private keys or secret values are
 * returned; no tables created on a request path.
 */
import {httpsOrigin} from './hosted-policy.js';
import {HEX,hex,sha} from './split-storage.js';
import {role} from './review-relay.js';
const enc=new TextEncoder();
const MEMBER={
 score_queue:['id','name','created','status','note','job_key'],
 player_slots:['source','package_hash','generation','last_revision','operation'],
 member_upload_receipts:['source','filename','bytes','created','receipt_sha','state','job_id'],
 member_api_sessions:['token_sha','group_id','scope','expires'],
 member_api_readback_scopes:['token_sha','source','package_hash','proof_sha'],
 member_api_attempts:['client_sha','window_id','attempts'],
 member_api_approved_sources:['source','package_hash','rights_sha','enabled'],
 member_visibility_proofs:['proof_sha','source','package_hash','rights_sha','previous_proof','body'],
 member_visible_slots:['source','package_hash','rights_sha','proof_sha','generation','enabled'],
 member_visibility_rollbacks:['rollback_sha','source','active_proof','previous_proof','body'],
 member_visibility_withdrawals:['withdrawal_sha','source','active_proof','body'],
};
const REVIEW={review_relay:['id','evidence_sha','correction_sha','state','created'],review_recovery_versions:['id','version','authorization_sha','authorization','envelope_sha','original_envelope_sha','recipient_sha','previous_sha']};
const headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'};
const send=(status,body=null)=>body===null?new Response(null,{status,headers}):Response.json(body,{status,headers});
async function auth(req,secret){
 const m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'');
 if(!HEX.test(secret||'')||!m)return false;
 const k=await crypto.subtle.importKey('raw',crypto.getRandomValues(new Uint8Array(32)),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);
 const tag=await crypto.subtle.sign('HMAC',k,enc.encode(secret));return crypto.subtle.verify('HMAC',k,tag,enc.encode(m[1]));
}
async function schema(db,tableMap){
 const result={};
 for(const [name,columns] of Object.entries(tableMap)){
  try{const rows=await db.prepare('PRAGMA table_info('+name+')').all();const found=new Set(rows.results.map(x=>x.name));result[name]=columns.every(c=>found.has(c));}
  catch{result[name]=false;}
 }
 return result;
}
async function inventory(env){
 // Counts only; no source IDs, recording names, scores or payload bytes.
 let cursor,seen=0,split=0,approved=0,legacy=0;
 try{
  do{
   const page=await env.BUCKET.list({prefix:'players/',limit:100,include:['customMetadata'],cursor});
   for(const obj of page.objects){
    if(++seen>1000)return {complete:false,split,approved,legacy};
    if(obj.customMetadata?.storage!=='split-v1'){legacy++;continue;}
    const source=obj.key.slice('players/'.length);if(!HEX.test(source))return {complete:false,split,approved,legacy};
    if(!await env.DB.prepare("SELECT id FROM score_queue WHERE id=? AND status='Published'").bind(source).first())continue;
    split++;
    const v=await env.DB.prepare("SELECT a.package_hash FROM member_visible_slots a JOIN member_visibility_proofs p ON p.proof_sha=a.proof_sha AND p.source=a.source AND p.package_hash=a.package_hash AND p.rights_sha=a.rights_sha WHERE a.source=? AND a.enabled=1").bind(source).first();
    if(v&&HEX.test(v.package_hash)&&await env.BUCKET.head('render-staging/'+source+'/'+v.package_hash+'/manifest.json'))approved++;
   }
   if(!page.truncated)return {complete:true,split,approved,legacy};
   if(!page.cursor||page.cursor===cursor)return {complete:false,split,approved,legacy};cursor=page.cursor;
  }while(true);
 }catch{return {complete:false,split,approved,legacy};}
}
async function ownerPin(env){
 try{const b=Uint8Array.from(atob(env.UEBEN_RECOVERY_OWNER_SPKI),x=>x.charCodeAt(0));
  if(!HEX.test(env.UEBEN_RECOVERY_OWNER_SHA||'')||await sha(b)!==env.UEBEN_RECOVERY_OWNER_SHA)return false;
  await crypto.subtle.importKey('spki',b,{name:'Ed25519'},false,['verify']);return true;
 }catch{return false}
}
async function edgeDigest(env,req){
 const ip=req.headers.get('cf-connecting-ip');if(!ip||ip.length>45||!HEX.test(env.UEBEN_MEMBER_RATE_KEY||''))return null;
 const k=await crypto.subtle.importKey('raw',enc.encode(env.UEBEN_MEMBER_RATE_KEY),{name:'HMAC',hash:'SHA-256'},false,['sign']);
 return hex(new Uint8Array(await crypto.subtle.sign('HMAC',k,enc.encode('ueben-preflight-edge:'+ip))));
}
export async function hostedPreflight(req,env){
 const u=new URL(req.url),recovery=u.pathname==='/worker-recovery-preflight';
 if(!recovery&&u.pathname!=='/worker-hosted-preflight')return null;
 if(req.method!=='GET'||u.search||req.headers.has('origin')||!env.DB||!env.BUCKET)return send(403);
 if(recovery){
  if(env.UEBEN_RECOVERY_PREFLIGHT_ENABLED!=='1'||u.origin!==httpsOrigin(env.UEBEN_RECOVERY_ORIGIN)||await role(req,env)!=='worker')return send(403);
  return send(200,{format:'ueben-private-recovery-preflight-1',origin:u.origin,deployment_pin_ok:HEX.test(env.UEBEN_RECOVERY_DEPLOYMENT_SHA||''),owner_public_pin_ok:await ownerPin(env),recovery_active:env.UEBEN_RECOVERY_ENABLED==='1',schema:await schema(env.DB,REVIEW)});
 }
 if(env.UEBEN_HOSTED_PREFLIGHT_ENABLED!=='1'||u.origin!==httpsOrigin(env.UEBEN_MEMBER_API_ORIGIN)||!httpsOrigin(env.UEBEN_MEMBER_FRONTEND_ORIGIN)||!await auth(req,env.UEBEN_MEMBER_APPROVAL_SECRET))return send(403);
 const roles=[env.UEBEN_MEMBER_RATE_KEY,env.UEBEN_UPLOAD_INTAKE_SECRET,env.UEBEN_MEMBER_APPROVAL_SECRET,env.UEBEN_MEMBER_READBACK_SECRET,env.UEBEN_PUBLISH_SECRET,env.UEBEN_REVISION_SECRET,env.UEBEN_SOURCE_REGISTER_SECRET];
 const legacy=[env.CHOIR_ACCESS,env.CHOIR_UPLOAD,env.CHOIR_UNWRAP];
 return send(200,{format:'ueben-hosted-member-preflight-1',origin:u.origin,frontend:env.UEBEN_MEMBER_FRONTEND_ORIGIN,roles_distinct:roles.every(x=>typeof x==='string'&&HEX.test(x))&&legacy.every(x=>typeof x==='string'&&x.length>0)&&new Set([...roles,...legacy]).size===roles.length+legacy.length,routes_active:env.UEBEN_HOSTED_ROUTES_ENABLED==='1',runtime_colo:typeof req.cf?.colo==='string'&&/^[A-Z]{3}$/.test(req.cf.colo),edge_digest:await edgeDigest(env,req),schema:await schema(env.DB,MEMBER),inventory:await inventory(env)});
}
