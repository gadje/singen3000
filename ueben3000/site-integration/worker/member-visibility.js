/** Independent member-visible pointer, gated by exact verified publication.
 * Synthetic local mode only: no production service route/credential.
 * Previous approved immutable audio stays readable until atomic approval swap.
 */
import {hostedAllowed} from './hosted-policy.js';
import {HEX,hex,sha,readExact,readManifest,manifestPath,stemPath,MANIFEST_MAX,STEM_MAX} from './split-storage.js';
import {checkMetadata} from './pieces.js';
const enc=new TextEncoder();
const exact=(d,k)=>d&&typeof d==='object'&&!Array.isArray(d)&&Object.keys(d).sort().join(',')===k.slice().sort().join(',');
const canonical=d=>JSON.stringify(Object.fromEntries(Object.keys(d).sort().map(k=>[k,d[k]])));
const hashes=(...values)=>values.every(x=>typeof x==='string'&&HEX.test(x));
export const VISIBILITY_DDL=[
 'CREATE TABLE IF NOT EXISTS member_visibility_proofs(proof_sha TEXT PRIMARY KEY, source TEXT NOT NULL, package_hash TEXT NOT NULL, rights_sha TEXT NOT NULL, previous_proof TEXT, body TEXT NOT NULL)',
 'CREATE TABLE IF NOT EXISTS member_visible_slots(source TEXT PRIMARY KEY, package_hash TEXT NOT NULL, rights_sha TEXT NOT NULL, proof_sha TEXT NOT NULL, generation INTEGER NOT NULL, enabled INTEGER NOT NULL CHECK(enabled IN (0,1)))',
 'CREATE TABLE IF NOT EXISTS member_visibility_rollbacks(rollback_sha TEXT PRIMARY KEY,source TEXT NOT NULL,active_proof TEXT NOT NULL,previous_proof TEXT NOT NULL,body TEXT NOT NULL)',
 'CREATE TABLE IF NOT EXISTS member_visibility_withdrawals(withdrawal_sha TEXT PRIMARY KEY,source TEXT NOT NULL,active_proof TEXT NOT NULL,body TEXT NOT NULL)'
];
async function allowed(req,env){
 const secret=env.UEBEN_MEMBER_APPROVAL_SECRET,m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'');
 if(!hashes(secret)||!m||[env.UEBEN_MEMBER_RATE_KEY,env.UEBEN_UPLOAD_INTAKE_SECRET,env.UEBEN_PUBLISH_SECRET,env.UEBEN_REVISION_SECRET,env.UEBEN_SOURCE_REGISTER_SECRET,env.UEBEN_REVIEW_WORKER_SECRET,env.UEBEN_REVIEW_DOT_SECRET,env.CHOIR_ACCESS,env.CHOIR_UPLOAD,env.CHOIR_UNWRAP].includes(secret))return false;
 const k=async s=>crypto.subtle.importKey('raw',enc.encode(s),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);const msg=enc.encode('ueben-member-visibility-v1');
 return crypto.subtle.verify('HMAC',await k(secret),await crypto.subtle.sign('HMAC',await k(m[1]),msg),msg);
}
async function smallJSON(req){
 if(req.headers.get('content-type')!=='application/json'||!req.body)return null;
 const r=req.body.getReader(),d=new TextDecoder('utf-8',{fatal:true});let text='',n=0;
 try{for(;;){const {done,value}=await r.read();if(done)break;n+=value.length;if(n>4096){await r.cancel();return null}text+=d.decode(value,{stream:true})}return JSON.parse(text+d.decode())}catch{return null}
}
async function complete(bucket,id,hash){
 const d=await readManifest(await bucket.get(manifestPath(id,hash)),id,hash);checkMetadata(d.metadata);
 for(const a of d.audio){const raw=await readExact(await bucket.get(stemPath(id,hash,a.part)),STEM_MAX);
  if(raw.length!==a.bytes||await sha(raw)!==a.sha256||!(raw[0]===73&&raw[1]===68&&raw[2]===51||raw[0]===255&&(raw[1]&224)===224))throw Error('Missing exact stem')}
}
async function currentPublished(env,id,hash){
 const p=await env.BUCKET.get('players/'+id);
 if(!p||p.customMetadata?.storage!=='split-v1')return false;
 const s=await env.DB.prepare('SELECT package_hash FROM player_slots WHERE source=?').bind(id).first();
 if(s)return s.package_hash===hash;
 return p.customMetadata.packageHash===hash&&await sha(await readExact(p,MANIFEST_MAX))===hash;
}
const slot=(db,id)=>db.prepare('SELECT * FROM member_visible_slots WHERE source=?').bind(id).first();
const proof=(db,h)=>db.prepare('SELECT * FROM member_visibility_proofs WHERE proof_sha=?').bind(h).first();
const view=r=>({source:r.source,package:r.package_hash,rights_sha:r.rights_sha,proof_sha:r.proof_sha,generation:r.generation,enabled:r.enabled===1});
const activated=(s,h)=>({ok:true,state:'approved',...view(s),operation_sha:h});
export async function memberVisibility(req,env,{localSynthetic=false,hosted=false}={}){
 const headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'};
 const send=(b,status=200)=>Response.json(b,{headers,status});
 const u=new URL(req.url);
 const synthetic=localSynthetic&&env.UEBEN_MEMBER_API_MODE==='synthetic-local'&&env.UEBEN_MEMBER_VISIBILITY_MODE==='synthetic-local';
 const production=!localSynthetic&&hostedAllowed(req,env,hosted);
 if((!synthetic&&!production)||env.UEBEN_MEMBER_STABLE_SLOT!=='1'||env.UEBEN_REVISION_ENABLED!=='1'||u.origin!==env.UEBEN_MEMBER_API_ORIGIN||u.pathname!=='/member-visibility'||req.headers.has('origin'))return send({message:'Unavailable'},403);
 if(!await allowed(req,env))return send({message:'Unauthorized'},401);
 const db=env.DB,bucket=env.BUCKET,action=u.searchParams.get('action');
 if(!db||!bucket)return send({message:'Unavailable'},503);
 if(req.method==='GET'&&action==='status'&&u.searchParams.size===2){
  const source=u.searchParams.get('source');if(!hashes(source))return send({message:'Invalid scope'},400);
  const r=await slot(db,source);return r?send(view(r)):send({message:'No member slot'},404);
 }
 if(u.searchParams.size!==1||req.method!=='POST'||!['approve','rollback','withdraw'].includes(action))return send({message:'Unsupported'},405);
 const b=await smallJSON(req);if(!b||b.origin!==u.origin||!hashes(b.source))return send({message:'Invalid scope'},400);
 const body=canonical(b),h=await sha(enc.encode(body)),current=await slot(db,b.source);
 try{
  if(action==='approve'){
   if(!exact(b,['format','source','package','rights_sha','stage_player_sha','publication_sha','readback_sha','origin','previous_proof','distribution_permission'])||b.format!=='ueben-member-visibility-proof-1'||b.distribution_permission!==true||!hashes(b.package,b.rights_sha,b.stage_player_sha,b.publication_sha,b.readback_sha)||!(b.previous_proof===null||hashes(b.previous_proof)))return send({message:'Independent rights and exact verification required'},400);
   const historical=await proof(db,h);
   if(historical)return current?.proof_sha===h&&current.enabled===1?send(activated(current,h)):send({message:'Historical approval is not active'},409);
   if(current?(current.enabled!==1||current.proof_sha!==b.previous_proof):b.previous_proof!==null)return send({message:'Member pointer changed'},409);
   if(!await currentPublished(env,b.source,b.package)||!await db.prepare("SELECT id FROM score_queue WHERE id=? AND status='Published'").bind(b.source).first())return send({message:'Exact published candidate missing'},409);
   await complete(bucket,b.source,b.package);
   // Both receipt and visible-pointer CAS share the D1 transaction. The old
   // slot remains readable if verification or transition fails.
   const condition=`EXISTS(SELECT 1 FROM score_queue WHERE id=? AND status='Published')
     AND (NOT EXISTS(SELECT 1 FROM player_slots WHERE source=?) OR EXISTS(SELECT 1 FROM player_slots WHERE source=? AND package_hash=?))
     AND ((? IS NULL AND NOT EXISTS(SELECT 1 FROM member_visible_slots WHERE source=?)) OR EXISTS(SELECT 1 FROM member_visible_slots WHERE source=? AND proof_sha=? AND enabled=1))`;
   const create=db.prepare(`INSERT OR IGNORE INTO member_visibility_proofs SELECT ?,?,?,?,?,? WHERE ${condition}`).bind(h,b.source,b.package,b.rights_sha,b.previous_proof,body,b.source,b.source,b.source,b.package,b.previous_proof,b.source,b.source,b.previous_proof);
   const activate=db.prepare(`INSERT INTO member_visible_slots SELECT ?,?,?,?,0,1 WHERE changes()=1 AND EXISTS(SELECT 1 FROM member_visibility_proofs WHERE proof_sha=?)
     ON CONFLICT(source) DO UPDATE SET package_hash=excluded.package_hash,rights_sha=excluded.rights_sha,proof_sha=excluded.proof_sha,generation=member_visible_slots.generation+1,enabled=1
     WHERE member_visible_slots.proof_sha=? AND member_visible_slots.enabled=1`).bind(b.source,b.package,b.rights_sha,h,h,b.previous_proof);
   await db.batch([create,activate]);
   const actual=await slot(db,b.source);return actual?.proof_sha===h&&actual.enabled===1?send(activated(actual,h),201):send({message:'Approval state changed'},409);
  }
  if(action==='rollback'){
   if(!exact(b,['format','source','active_proof','previous_proof','failed_readback_sha','origin'])||b.format!=='ueben-member-visibility-rollback-1'||!hashes(b.active_proof,b.previous_proof,b.failed_readback_sha)||b.active_proof===b.previous_proof)return send({message:'Invalid rollback'},400);
   const prior=await proof(db,b.previous_proof),active=await proof(db,b.active_proof);
   if(!prior||!active||prior.source!==b.source||active.source!==b.source||active.previous_proof!==prior.proof_sha)return send({message:'Unverified previous member package'},409);
   const history=await db.prepare('SELECT rollback_sha FROM member_visibility_rollbacks WHERE rollback_sha=?').bind(h).first();
   if(history)return current?.proof_sha===prior.proof_sha&&current.enabled===1?send({ok:true,state:'rolled_back',...view(current),operation_sha:h}):send({message:'Historical rollback not active'},409);
   if(current?.enabled!==1||current.proof_sha!==active.proof_sha||!await db.prepare("SELECT id FROM score_queue WHERE id=? AND status='Published'").bind(b.source).first())return send({message:'Member pointer changed'},409);
   await complete(bucket,b.source,prior.package_hash);
   const record=db.prepare("INSERT OR IGNORE INTO member_visibility_rollbacks SELECT ?,?,?,?,? WHERE EXISTS(SELECT 1 FROM member_visible_slots WHERE source=? AND proof_sha=? AND enabled=1)").bind(h,b.source,active.proof_sha,prior.proof_sha,body,b.source,active.proof_sha);
   const restore=db.prepare("UPDATE member_visible_slots SET package_hash=?,rights_sha=?,proof_sha=?,generation=generation+1 WHERE source=? AND proof_sha=? AND enabled=1 AND changes()=1 AND EXISTS(SELECT 1 FROM member_visibility_rollbacks WHERE rollback_sha=?)").bind(prior.package_hash,prior.rights_sha,prior.proof_sha,b.source,active.proof_sha,h);
   await db.batch([record,restore]);const actual=await slot(db,b.source);
   return actual?.proof_sha===prior.proof_sha&&actual.enabled===1?send({ok:true,state:'rolled_back',...view(actual),operation_sha:h}):send({message:'Rollback state changed'},409);
  }
  if(!exact(b,['format','source','active_proof','revocation_sha','origin'])||b.format!=='ueben-member-visibility-withdrawal-1'||!hashes(b.active_proof,b.revocation_sha))return send({message:'Exact revocation evidence required'},400);
  const old=await db.prepare('SELECT withdrawal_sha FROM member_visibility_withdrawals WHERE withdrawal_sha=?').bind(h).first();
  if(old)return current?.proof_sha===b.active_proof&&current.enabled===0?send({ok:true,state:'withdrawn',...view(current),operation_sha:h}):send({message:'Withdrawal not active'},409);
  if(current?.enabled!==1||current.proof_sha!==b.active_proof)return send({message:'Member pointer changed'},409);
  const record=db.prepare("INSERT OR IGNORE INTO member_visibility_withdrawals SELECT ?,?,?,? WHERE EXISTS(SELECT 1 FROM member_visible_slots WHERE source=? AND proof_sha=? AND enabled=1)").bind(h,b.source,b.active_proof,body,b.source,b.active_proof);
  const disable=db.prepare("UPDATE member_visible_slots SET enabled=0,generation=generation+1 WHERE source=? AND proof_sha=? AND enabled=1 AND changes()=1 AND EXISTS(SELECT 1 FROM member_visibility_withdrawals WHERE withdrawal_sha=?)").bind(b.source,b.active_proof,h);
  await db.batch([record,disable]);const actual=await slot(db,b.source);
  return actual?.proof_sha===b.active_proof&&actual.enabled===0?send({ok:true,state:'withdrawn',...view(actual),operation_sha:h}):send({message:'Withdrawal state changed'},409);
 }catch{return send({message:'Exact member candidate unavailable'},503)}
}
