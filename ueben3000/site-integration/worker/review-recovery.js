/** Separate synthetic-only versioned recovery relay. Existing encrypted review
 * remains immutable. No production route or owner key is provisioned here.
 */
import {hostedRecoveryAllowed} from './hosted-policy.js';
import {role,bounded,envelope} from './review-relay.js';
const HEX=/^[a-f0-9]{64}$/,MAX=16*1024*1024,MAX_VERSION=16,WINDOW=86400;
const enc=new TextEncoder(),dec=new TextDecoder('utf-8',{fatal:true});
const sha=async b=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',b))].map(x=>x.toString(16).padStart(2,'0')).join('');
const canonical=x=>JSON.stringify(Object.fromEntries(Object.keys(x).sort().map(k=>[k,x[k]])));
const exact=(d,keys)=>d&&typeof d==='object'&&!Array.isArray(d)&&Object.keys(d).sort().join(',')===keys.slice().sort().join(',');
const base64=x=>{if(typeof x!=='string'||x.length>4096)throw Error('Invalid base64');const s=atob(x);if(btoa(s)!==x)throw Error('Non-canonical base64');return Uint8Array.from(s,c=>c.charCodeAt(0))};
const bodyFields=['format','deployment_sha','review_id','source_sha','input_sha','evidence_sha','packet_sha','original_envelope_sha','previous_envelope_sha','replacement_recipient_sha','version','issued_at','expires_at','nonce'];
export const RECOVERY_DDL=`CREATE TABLE IF NOT EXISTS review_recovery_versions (
 id TEXT NOT NULL, version INTEGER NOT NULL, authorization_sha TEXT NOT NULL UNIQUE,
 authorization TEXT NOT NULL, envelope_sha TEXT NOT NULL, original_envelope_sha TEXT NOT NULL,
 recipient_sha TEXT NOT NULL, previous_sha TEXT NOT NULL, PRIMARY KEY(id,version))`;
async function verifyAuthorization(header,env,id,version,now){
 const raw=base64(header),a=JSON.parse(dec.decode(raw));if(!exact(a,['body','signature'])||!exact(a.body,bodyFields))throw Error('Invalid authorization');
 const b=a.body;
 if(b.format!=='ueben-review-key-loss-reissue-1'||b.review_id!==id||b.version!==version||b.deployment_sha!==env.UEBEN_RECOVERY_DEPLOYMENT_SHA||
    !bodyFields.filter(k=>!['format','version','issued_at','expires_at'].includes(k)).every(k=>typeof b[k]==='string'&&HEX.test(b[k]))||
    !Number.isSafeInteger(b.issued_at)||!Number.isSafeInteger(b.expires_at)||b.issued_at<0||b.issued_at>now||b.expires_at<=b.issued_at||b.expires_at-b.issued_at>WINDOW)throw Error('Scope differs');
 const signature=base64(a.signature),pub=base64(env.UEBEN_RECOVERY_OWNER_SPKI);
 if(signature.length!==64||!HEX.test(env.UEBEN_RECOVERY_OWNER_SHA||'')||await sha(pub)!==env.UEBEN_RECOVERY_OWNER_SHA)throw Error('Owner key differs');
 const key=await crypto.subtle.importKey('spki',pub,{name:'Ed25519'},false,['verify']);
 const signed=canonical(b);
 if(!await crypto.subtle.verify('Ed25519',key,signature,enc.encode(signed)))throw Error('Unverified authorization');
 const normalized=JSON.stringify({body:JSON.parse(signed),signature:a.signature});
 if(dec.decode(raw)!==normalized)throw Error('Non-canonical authorization');
 return {b,authorization:header,authorization_sha:await sha(raw),expired:now>b.expires_at};
}
const path=(id,version,h)=>'review-recovery/'+id+'/'+version+'/'+h;
const receipt=r=>({id:r.id,version:r.version,authorization_sha:r.authorization_sha,envelope_sha:r.envelope_sha,original_envelope_sha:r.original_envelope_sha,recipient_sha:r.recipient_sha,previous_sha:r.previous_sha});
async function read(bucket,k,h){
 const o=await bucket.get(k);if(!o||o.size>MAX)return null;const raw=new Uint8Array(await o.arrayBuffer());return await sha(raw)===h?raw:null;
}
export async function reviewRecovery(req,env,{localSynthetic=false,hosted=false,now=()=>Math.floor(Date.now()/1000)}={}){
 const headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'};
 const send=(data,status=200)=>Response.json(data,{headers,status});
 const u=new URL(req.url);
 const synthetic=localSynthetic&&env.UEBEN_RECOVERY_MODE==='synthetic-local'&&u.protocol==='http:'&&['localhost','127.0.0.1'].includes(u.hostname);
 const production=!localSynthetic&&hostedRecoveryAllowed(req,env,hosted)&&!req.headers.has('origin');
 if((!synthetic&&!production)||u.pathname!=='/review-recovery')return send({message:'Unavailable'},403);
 const who=await role(req,env);if(!who)return send({message:'Unauthorized'},401);
 const db=env.DB,bucket=env.BUCKET,q=u.searchParams,id=q.get('id'),action=q.get('action'),v=q.get('version'),version=Number(v);
 if(!db||!bucket||!HEX.test(id||'')||!HEX.test(env.UEBEN_RECOVERY_DEPLOYMENT_SHA||''))return send({message:'Invalid scope'},400);
 const latest=action==='latest';
 if(q.size!==(latest?2:3)||(!latest&&(!/^([1-9]|1[0-6])$/.test(v||'')||!Number.isSafeInteger(version)))||(latest&&v!==null))return send({message:'Invalid version'},400);
 const get=()=>db.prepare('SELECT * FROM review_recovery_versions WHERE id=? AND version=?').bind(id,version).first();
 const getLatest=()=>db.prepare('SELECT * FROM review_recovery_versions WHERE id=? ORDER BY version DESC LIMIT 1').bind(id).first();
 const original=await db.prepare("SELECT id,evidence_sha,correction_sha,state FROM review_relay WHERE id=?").bind(id).first();
 if(!original||original.state!=='pending'||original.correction_sha!==null)return send({message:'Review not pending'},409);
 if(req.method==='GET'){
  if(action==='latest'&&who==='dot'){const r=await getLatest();return r&&r.original_envelope_sha===original.evidence_sha?send(receipt(r)):send({message:'No recovery'},404)}
  if(action==='status'&&who==='worker'){const r=await get();return r&&r.original_envelope_sha===original.evidence_sha?send(receipt(r)):send({message:'No recovery'},404)}
  if(action!=='evidence'||who!=='dot')return send({message:'Forbidden'},403);
  const r=await getLatest();if(!r||r.version!==version||r.original_envelope_sha!==original.evidence_sha)return send({message:'Recovery not current'},409);
  const raw=await read(bucket,path(id,version,r.envelope_sha),r.envelope_sha);if(!raw)return send({message:'Stored recovery unavailable'},409);
  return new Response(raw,{headers:{...headers,'Content-Type':'application/json','X-Review-SHA256':r.envelope_sha,'X-Recovery-Authorization':r.authorization}});
 }
 if(req.method!=='POST'||action!=='offer'||who!=='worker')return send({message:'Forbidden'},403);
 let a;try{a=await verifyAuthorization(req.headers.get('X-Recovery-Authorization'),env,id,version,now())}catch{return send({message:'Invalid recovery authorization'},403)}
 if(a.b.original_envelope_sha!==original.evidence_sha)return send({message:'Original encrypted offer differs'},409);
 const h=req.headers.get('X-Review-SHA256')||'',raw=await bounded(req);if(!HEX.test(h)||!raw||!envelope(raw,id,'evidence')||await sha(raw)!==h)return send({message:'Invalid encrypted recovery'},400);
 const r=await get();
 if(r){
  if(r.authorization_sha!==a.authorization_sha||r.envelope_sha!==h||r.original_envelope_sha!==original.evidence_sha||r.previous_sha!==a.b.previous_envelope_sha||r.recipient_sha!==a.b.replacement_recipient_sha)return send({message:'Recovery conflict'},409);
  return await read(bucket,path(id,version,h),h)?send(receipt(r)):send({message:'Stored recovery unavailable'},409);
 }
 if(a.expired)return send({message:'Authorization expired'},403);
 const prev=await getLatest(),expected=prev?prev.envelope_sha:original.evidence_sha;
 if(version!==(prev?prev.version+1:1)||version>MAX_VERSION||a.b.previous_envelope_sha!==expected||h===expected||h===original.evidence_sha)return send({message:'Version or parent differs'},409);
 const k=path(id,version,h),put=await bucket.put(k,raw,{onlyIf:{etagDoesNotMatch:'*'},httpMetadata:{contentType:'application/json'}});
 if(!put&&!await read(bucket,k,h))return send({message:'Stored recovery conflict'},409);
 // CAS on original pending state and prior version, including concurrent
 // offers/correction. Orphan ciphertext remains harmless and immutable.
 await db.prepare(`INSERT OR IGNORE INTO review_recovery_versions
 SELECT ?,?,?,?,?,?,?,? WHERE EXISTS(SELECT 1 FROM review_relay WHERE id=? AND state='pending' AND correction_sha IS NULL AND evidence_sha=?)
 AND COALESCE((SELECT MAX(version) FROM review_recovery_versions WHERE id=?),0)=?`)
 .bind(id,version,a.authorization_sha,a.authorization,h,a.b.original_envelope_sha,a.b.replacement_recipient_sha,a.b.previous_envelope_sha,id,original.evidence_sha,id,version-1).run();
 const committed=await get();
 return committed&&committed.authorization_sha===a.authorization_sha&&committed.envelope_sha===h?send(receipt(committed),201):send({message:'Recovery state changed'},409);
}
