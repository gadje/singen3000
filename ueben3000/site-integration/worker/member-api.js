/** Inactive production-shaped member API; explicitly synthetic local mode only.
 * Persistent D1 short-lived opaque roles, exact-approved split-package reads,
 * no legacy decryption key or long-lived ticket leaves the backend.
 */
import {hostedAllowed,trustedCloudflareClient} from './hosted-policy.js';
import {checkMetadata} from './pieces.js';
import {HEX,hex,sha,readManifest,manifestPath,streamSplitPlayer} from './split-storage.js';
import {queue,ticket} from './queue.js';
import {admitMemberUpload,UPLOAD_DDL} from './member-upload.js';
const enc=new TextEncoder();
const SIG='member-api-rate-v1:';
export const MEMBER_DDL=[...UPLOAD_DDL,
 'CREATE TABLE IF NOT EXISTS member_api_sessions (token_sha TEXT PRIMARY KEY, group_id TEXT NOT NULL, scope TEXT NOT NULL CHECK(scope IN (\'listen\',\'upload\')), expires INTEGER NOT NULL)',
 'CREATE INDEX IF NOT EXISTS member_api_session_group ON member_api_sessions(group_id)',
 'CREATE INDEX IF NOT EXISTS member_api_session_expiry ON member_api_sessions(expires)',
 'CREATE TABLE IF NOT EXISTS member_api_readback_scopes (token_sha TEXT PRIMARY KEY, source TEXT NOT NULL, package_hash TEXT NOT NULL, proof_sha TEXT NOT NULL)',
 'CREATE TABLE IF NOT EXISTS member_api_attempts (client_sha TEXT NOT NULL, window_id INTEGER NOT NULL, attempts INTEGER NOT NULL, PRIMARY KEY(client_sha,window_id))',
 'CREATE TABLE IF NOT EXISTS member_api_approved_sources (source TEXT PRIMARY KEY,package_hash TEXT NOT NULL,rights_sha TEXT NOT NULL,enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))',
];
const routeMethods={'/v1/session':['POST'],'/v1/logout':['POST'],'/v1/catalogue':['GET'],'/v1/piece':['GET'],'/v1/upload-queue':['GET'],'/v1/upload-score':['POST']};
const exact=(d,keys)=>d&&typeof d==='object'&&!Array.isArray(d)&&Object.keys(d).sort().join(',')===keys.slice().sort().join(',');
function configuredOrigin(value,local){try{const u=new URL(value);return u.username||u.password||u.search||u.hash||u.pathname!=='/'||!(u.protocol==='https:'||local&&u.protocol==='http:'&&['127.0.0.1','localhost'].includes(u.hostname))?null:u.origin}catch{return null}}
async function boundedJSON(req){
 if(!/^application\/json(?:;|$)/i.test(req.headers.get('content-type')||'')||!req.body)return null;
 const stream=req.body.getReader(),dec=new TextDecoder();let size=0,text='';
 for(;;){const {done,value}=await stream.read();if(done)break;size+=value.length;if(size>1024){await stream.cancel();return null;}text+=dec.decode(value,{stream:true});}
 try{return JSON.parse(text+dec.decode())}catch{return null}
}
async function hmac(key,value){return new Uint8Array(await crypto.subtle.sign('HMAC',await crypto.subtle.importKey('raw',enc.encode(key),{name:'HMAC',hash:'SHA-256'},false,['sign']),enc.encode(value)))}
async function passwordRole(password,env){
 // Constant-time WebCrypto verification, no globally reusable derived password
 // material returned. Legacy secrets are read only inside the private backend.
 const key=await crypto.subtle.importKey('raw',crypto.getRandomValues(new Uint8Array(32)),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);
 const member=await crypto.subtle.sign('HMAC',key,enc.encode(env.CHOIR_ACCESS));
 const uploader=await crypto.subtle.sign('HMAC',key,enc.encode(env.CHOIR_UPLOAD||''));
 const isMember=await crypto.subtle.verify('HMAC',key,member,enc.encode(password));
 const isAdmin=await crypto.subtle.verify('HMAC',key,uploader,enc.encode(password));
 return env.CHOIR_UPLOAD&&isAdmin?'upload':isMember?'listen':null;
}
async function attemptAllowed(db,env,client,now,limit){
 if(typeof client!=='string'||!client||client.length>128)return false;
 const k=hex(await hmac(env.UEBEN_MEMBER_RATE_KEY,SIG+client)),window=Math.floor(now/300000);
 // Atomic fixed-window limiter scoped to actual trusted ingress identity.
 // No IP/client identity stored plaintext; do not accept client-supplied header.
 const q=await db.prepare(`INSERT INTO member_api_attempts(client_sha,window_id,attempts) VALUES(?,?,1)
 ON CONFLICT(client_sha,window_id) DO UPDATE SET attempts=attempts+1 WHERE attempts < ?`).bind(k,window,limit).run();
 return q.meta.changes===1;
}
async function issue(db,admin,now,ttl){
 const expiry=now+ttl,group=hex(crypto.getRandomValues(new Uint8Array(32))),listen=hex(crypto.getRandomValues(new Uint8Array(32))),upload=admin?hex(crypto.getRandomValues(new Uint8Array(32))):null;
 const row=async(t,scope)=>db.prepare('INSERT INTO member_api_sessions VALUES(?,?,?,?)').bind(await sha(enc.encode(t)),group,scope,expiry);
 const statements=[await row(listen,'listen')];if(upload)statements.push(await row(upload,'upload'));
 await db.batch(statements);return {listen,upload,expiresAt:expiry};
}
async function cap(req,db,scope,now){
 const m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'');if(!m)return null;
 const r=await db.prepare('SELECT s.token_sha,s.group_id,s.scope,s.expires,b.source AS bound_source,b.package_hash AS bound_package,b.proof_sha AS bound_proof FROM member_api_sessions s LEFT JOIN member_api_readback_scopes b ON b.token_sha=s.token_sha WHERE s.token_sha=?').bind(await sha(enc.encode(m[1]))).first();
 if(!r||r.expires<=now||scope&&r.scope!==scope)return null;
 // Session and restricted scope are read in one atomic statement, so a
 // concurrent revocation cannot accidentally widen a readback capability.
 return {token_sha:r.token_sha,group_id:r.group_id,scope:r.scope,expires:r.expires,readback:r.bound_source?{source:r.bound_source,package_hash:r.bound_package,proof_sha:r.bound_proof}:null};
}
async function exactApproved(env,id){
 if(!HEX.test(id))return null;
 const stable=env.UEBEN_MEMBER_STABLE_SLOT==='1';
 const r=await env.DB.prepare(stable?
  "SELECT a.package_hash,a.rights_sha FROM member_visible_slots a JOIN member_visibility_proofs p ON p.proof_sha=a.proof_sha AND p.source=a.source AND p.package_hash=a.package_hash AND p.rights_sha=a.rights_sha JOIN score_queue q ON q.id=a.source AND q.status='Published' WHERE a.source=? AND a.enabled=1":
  "SELECT a.package_hash,a.rights_sha FROM member_api_approved_sources a JOIN score_queue q ON q.id=a.source AND q.status='Published' WHERE a.source=? AND a.enabled=1").bind(id).first();
 if(!r||!HEX.test(r.package_hash)||!HEX.test(r.rights_sha))return null;
 // Check the currently published immutable identity, not merely an old object.
 const p=await env.BUCKET.head('players/'+id);if(!p||p.customMetadata?.storage!=='split-v1')return null;
 const slot=env.UEBEN_REVISION_ENABLED==='1'?await env.DB.prepare('SELECT package_hash FROM player_slots WHERE source=?').bind(id).first():null;
 const current=slot?.package_hash||p.customMetadata?.packageHash;if(!stable&&current!==r.package_hash)return null;
 const obj=await env.BUCKET.get(manifestPath(id,r.package_hash));const d=await readManifest(obj,id,r.package_hash);checkMetadata(d.metadata);
 // Callers stream exact approved candidate even if mutable pointer races.
 return {id,hash:r.package_hash,metadata:d.metadata};
}
/** Dedicated machine readback role. Creates an exact-source/approved-proof
 * short-lived listen capability, never a normal member or upload session.
 * The machine never needs the choir's password.
 */
export async function memberReadbackSession(req,env,{localSynthetic=false,hosted=false,now=()=>Date.now()}={}){
 const headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'};
 const response=(status,body=null)=>body===null?new Response(null,{status,headers}):Response.json(body,{status,headers});
 const u=new URL(req.url),back=configuredOrigin(env.UEBEN_MEMBER_API_ORIGIN,localSynthetic);
 const synthetic=localSynthetic&&env.UEBEN_MEMBER_API_MODE==='synthetic-local';
 const production=!localSynthetic&&hostedAllowed(req,env,hosted);
 if((!synthetic&&!production)||u.origin!==back||u.pathname!=='/worker-member-readback'||u.search||req.headers.has('origin')||req.method!=='POST'||env.UEBEN_MEMBER_STABLE_SLOT!=='1')return response(403);
 const secret=env.UEBEN_MEMBER_READBACK_SECRET,m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'');
 if(!HEX.test(secret||'')||!m||[env.UEBEN_MEMBER_RATE_KEY,env.UEBEN_MEMBER_APPROVAL_SECRET,env.UEBEN_UPLOAD_INTAKE_SECRET,env.UEBEN_REVIEW_WORKER_SECRET,env.UEBEN_REVIEW_DOT_SECRET,env.CHOIR_ACCESS,env.CHOIR_UPLOAD,env.CHOIR_UNWRAP].includes(secret))return response(401);
 const key=await crypto.subtle.importKey('raw',crypto.getRandomValues(new Uint8Array(32)),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);
 const tag=await crypto.subtle.sign('HMAC',key,enc.encode(secret));if(!await crypto.subtle.verify('HMAC',key,tag,enc.encode(m[1])))return response(401);
 try{
  const v=await boundedJSON(req);if(!exact(v,['source','package','proof_sha'])||![v.source,v.package,v.proof_sha].every(x=>typeof x==='string'&&HEX.test(x)))return response(400);
  const x=await exactApproved(env,v.source),r=await env.DB.prepare('SELECT package_hash,proof_sha,enabled FROM member_visible_slots WHERE source=?').bind(v.source).first();
  if(!x||!r||r.enabled!==1||r.package_hash!==x.hash||x.hash!==v.package||r.proof_sha!==v.proof_sha)return response(409);
  const at=now();if(!Number.isSafeInteger(at))return response(503);
  const token=hex(crypto.getRandomValues(new Uint8Array(32))),t=await sha(enc.encode(token)),g=hex(crypto.getRandomValues(new Uint8Array(32))),expiresAt=at+120000;
  // Do not create a usable broad session without its binding, even on failure.
  await env.DB.batch([env.DB.prepare('INSERT INTO member_api_readback_scopes VALUES(?,?,?,?)').bind(t,v.source,v.package,v.proof_sha),env.DB.prepare('INSERT INTO member_api_sessions VALUES(?,?,?,?)').bind(t,g,'listen',expiresAt)]);
  return response(201,{listen:token,expiresAt,source:v.source,package:v.package,proof_sha:v.proof_sha});
 }catch{return response(503)}
}
/** Caller must provide trusted platform client identity; never a supplied HTTP header.
 * Only local synthetic activation is presently implemented; no production route.
 */
export async function memberApi(req,env,{localSynthetic=false,hosted=false,trustedClientId=null,now=()=>Date.now()}={}){
 const front=configuredOrigin(env.UEBEN_MEMBER_FRONTEND_ORIGIN,localSynthetic),back=configuredOrigin(env.UEBEN_MEMBER_API_ORIGIN,localSynthetic);
 const u=new URL(req.url),requestOrigin=req.headers.get('origin');const basic={'Cache-Control':'private, no-store','Vary':'Origin','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex'};
 const synthetic=localSynthetic&&env.UEBEN_MEMBER_API_MODE==='synthetic-local';
 const production=hostedAllowed(req,env,hosted)&&!localSynthetic;
 if(production)trustedClientId=trustedCloudflareClient(req,env);
 if((!synthetic&&!production)||!front||!back||front===back||u.origin!==back||requestOrigin!==front)return new Response(null,{status:403,headers:basic});
 const headers={...basic,'Access-Control-Allow-Origin':front};const response=(status,body=null,more={})=>body===null?new Response(null,{status,headers:{...headers,...more}}):Response.json(body,{status,headers:{...headers,...more}});
 const path=u.pathname;const methods=routeMethods[path];if(!methods)return response(404);
 const time=now(),ttl=Number(env.UEBEN_MEMBER_TTL_MS),limit=Number(env.UEBEN_MEMBER_RATE_LIMIT);
 if(!env.DB||!env.BUCKET||!env.CHOIR_ACCESS||!env.CHOIR_UNWRAP||env.CHOIR_ACCESS===env.CHOIR_UPLOAD||!HEX.test(env.UEBEN_MEMBER_RATE_KEY||'')||!Number.isSafeInteger(time)||!Number.isSafeInteger(ttl)||ttl<1||ttl>900000||!Number.isSafeInteger(limit)||limit<1||limit>100)return response(503);
 if(req.method==='OPTIONS'){
  const method=req.headers.get('access-control-request-method'),names=(req.headers.get('access-control-request-headers')||'').toLowerCase().split(',').map(x=>x.trim()).filter(Boolean);
  if(!methods.includes(method)||names.some(n=>!['authorization','content-type','accept','x-name'].includes(n)))return response(403);
  return response(204,null,{'Access-Control-Allow-Methods':methods.join(', '),'Access-Control-Allow-Headers':'Authorization, Content-Type, Accept, X-Name','Access-Control-Max-Age':'60'});
 }
 if(!methods.includes(req.method))return response(405);
 if(path!=='/v1/piece'&&u.search)return response(400);
 try{
  if(path==='/v1/session'){
   if(!await attemptAllowed(env.DB,env,trustedClientId,time,limit))return response(429);
   const v=await boundedJSON(req);if(!exact(v,['password'])||typeof v.password!=='string'||!v.password.length||v.password.length>128)return response(400);
   const role=await passwordRole(v.password,env);if(!role)return response(401);return response(200,await issue(env.DB,role==='upload',time,ttl));
  }
  if(path==='/v1/logout'){const s=await cap(req,env.DB,null,time);if(!s)return response(401);await env.DB.batch([env.DB.prepare('DELETE FROM member_api_sessions WHERE group_id=?').bind(s.group_id),env.DB.prepare('DELETE FROM member_api_readback_scopes WHERE token_sha=?').bind(s.token_sha)]);return response(204);}
  if(path==='/v1/upload-queue'||path==='/v1/upload-score'){
   if(!await cap(req,env.DB,'upload',time))return response(403);
   if(path==='/v1/upload-score')return await admitMemberUpload(req,env,headers,{localSynthetic,hosted:production,now});
   // Internal legacy capability used only server-side for existing protected
   // upload logic. Never returned to the frontend, never stored in Pages.
   const h=new Headers(req.headers);h.set('Authorization','Bearer '+await ticket(env));
   const internal=new Request(back+'/scores',{method:req.method,headers:h,body:req.method==='POST'?req.body:undefined});
   return await queue(internal,env,headers);
  }
  const session=await cap(req,env.DB,'listen',time);if(!session)return response(401);
  if(path==='/v1/catalogue'){
   if(session.readback)return response(403);
   const table=env.UEBEN_MEMBER_STABLE_SLOT==='1'?'member_visible_slots':'member_api_approved_sources';const rows=await env.DB.prepare("SELECT a.source FROM "+table+" a JOIN score_queue q ON q.id=a.source AND q.status='Published' WHERE a.enabled=1 ORDER BY a.source LIMIT 1001").all();if(rows.results.length>1000)return response(503);
   const entries=[];for(const row of rows.results){const x=await exactApproved(env,row.source);if(x)entries.push({id:x.id,title:x.metadata.title,composer:x.metadata.composer,parts:x.metadata.voices.length,bpm:x.metadata.bpm});}
   entries.sort((a,b)=>a.title.localeCompare(b.title)||a.id.localeCompare(b.id));return response(200,{pieces:entries});
  }
  if(u.searchParams.size!==1||!u.searchParams.has('id')||!HEX.test(u.searchParams.get('id')))return response(400);
  const id=u.searchParams.get('id');if(session.readback&&session.readback.source!==id)return response(403);
  const x=await exactApproved(env,id);if(!x)return response(404);
  if(session.readback){const slot=await env.DB.prepare('SELECT package_hash,proof_sha,enabled FROM member_visible_slots WHERE source=?').bind(id).first();if(!slot||slot.enabled!==1||slot.proof_sha!==session.readback.proof_sha||slot.package_hash!==session.readback.package_hash||x.hash!==session.readback.package_hash)return response(403);}
  return await streamSplitPlayer(await env.BUCKET.get(manifestPath(x.id,x.hash)),env.BUCKET,x.id,headers,x.hash);
 }catch{return response(503)} // never return raw DB/auth/asset diagnostics
}

/** Synthetic maintenance proof: prune expired hashed sessions and old rate windows.
 * Actual periodic maintenance needs an explicitly configured private controller.
 */
export async function pruneMemberFixture(env,time,{localSynthetic=false}={}){
 if(!localSynthetic||env.UEBEN_MEMBER_API_MODE!=='synthetic-local'||!Number.isSafeInteger(time)||time<0)throw Error('Explicit synthetic maintenance only');
 const results=await env.DB.batch([env.DB.prepare('DELETE FROM member_api_sessions WHERE expires<=?').bind(time),env.DB.prepare('DELETE FROM member_api_attempts WHERE window_id<?').bind(Math.floor((time-86400000)/300000)),env.DB.prepare('DELETE FROM member_api_readback_scopes WHERE NOT EXISTS(SELECT 1 FROM member_api_sessions s WHERE s.token_sha=member_api_readback_scopes.token_sha)')]);
 return {expiredSessions:results[0].meta.changes,oldRateWindows:results[1].meta.changes};
}
