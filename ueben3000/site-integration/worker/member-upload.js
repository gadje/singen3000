/** Inactive synthetic upload-provenance bridge. Source possession is not rights.
 * Existing legacy uploads/Drive queue rows never become new member receipts by
 * inference. Only an authenticated newly submitted exact PDF can create one.
 */
import {hostedAllowed} from './hosted-policy.js';
import {HEX,hex,sha,readExact} from './split-storage.js';
const MAX=20*1024*1024, enc=new TextEncoder();
const proofFormat='ueben-member-upload-receipt-1';
export const UPLOAD_DDL=[`CREATE TABLE IF NOT EXISTS member_upload_receipts (source TEXT PRIMARY KEY,filename TEXT NOT NULL,bytes INTEGER NOT NULL,created INTEGER NOT NULL,receipt_sha TEXT NOT NULL,state TEXT NOT NULL CHECK(state IN ('staging','queued','admitted')),job_id TEXT)`,`CREATE INDEX IF NOT EXISTS member_upload_state ON member_upload_receipts(state,created)`];
const receipt=r=>({format:proofFormat,source_sha:r.source,filename:r.filename,bytes:r.bytes,created:r.created,origin:'authenticated-member-upload'});
const receiptSHA=async r=>sha(enc.encode(JSON.stringify(receipt(r))));
const exact=(d,keys)=>d&&typeof d==='object'&&!Array.isArray(d)&&Object.keys(d).sort().join(',')===keys.slice().sort().join(',');
async function bounded(req,limit){if(!req.body)throw Error('Missing body');let parts=[],size=0;const rd=req.body.getReader();for(;;){const {done,value}=await rd.read();if(done)break;size+=value.length;if(size>limit){await rd.cancel();throw Error('Body too large')}parts.push(value)}const bytes=new Uint8Array(size);let offset=0;for(const p of parts){bytes.set(p,offset);offset+=p.length}return bytes;}
function validPDF(raw){const dec=new TextDecoder();return raw.length>=20&&/^%PDF-[12]\.\d/.test(dec.decode(raw.slice(0,8)))&&dec.decode(raw.slice(-2048)).includes('%%EOF');}
async function get(db,id){return db.prepare('SELECT * FROM member_upload_receipts WHERE source=?').bind(id).first()}
const queued=(db,id)=>db.prepare('SELECT id,name,status,job_key FROM score_queue WHERE id=?').bind(id).first();
async function verifiedObject(env,r){const raw=await readExact(await env.BUCKET.get('scores/'+r.source),MAX);if(raw.length!==r.bytes||!validPDF(raw)||await sha(raw)!==r.source||await receiptSHA(r)!==r.receipt_sha)throw Error('Exact upload receipt/bytes mismatch');return raw;}
export async function admitMemberUpload(req,env,headers,{localSynthetic=false,hosted=false,now=()=>Date.now()}={}){
 const send=(data,status=200)=>Response.json(data,{headers,status});if(!(localSynthetic&&env.UEBEN_MEMBER_API_MODE==='synthetic-local')&&!(!localSynthetic&&hostedAllowed(req,env,hosted)))return send({message:'Not enabled'},403);
 let name;try{name=decodeURIComponent(req.headers.get('x-name')||'').trim()}catch{};
 if(!name||name.length>200||!/^.+\.pdf$/i.test(name)||/[\\/\x00-\x1f]/.test(name)||req.headers.get('content-type')!=='application/pdf')return send({message:'Choose a PDF with a valid filename'},400);
 let raw;try{raw=await bounded(req,MAX)}catch{return send({message:'Choose a bounded PDF'},413)}if(!validPDF(raw))return send({message:'Incomplete PDF'},400);
 const source=await sha(raw);const db=env.DB,bucket=env.BUCKET;
 try{
  let r=await get(db,source);let old=await queued(db,source);
  if(await bucket.head('players/'+source))return send({message:'Already in library'},409);
  if(r&&['queued','admitted'].includes(r.state)){
   if(!old||old.name!==r.filename||await receiptSHA(r)!==r.receipt_sha)return send({message:'Upload needs reconciliation'},409);
   return send({ok:true,state:r.state,duplicate:true});
  }
  if(old)return send({message:'Existing queue entry needs independent provenance'},409);
  if(!r){const proposed={source,filename:name,bytes:raw.length,created:now()};if(!Number.isSafeInteger(proposed.created))return send({message:'Unavailable'},503);
   const hash=await receiptSHA(proposed);await db.prepare("INSERT OR IGNORE INTO member_upload_receipts VALUES(?,?,?,?,?,'staging',NULL)").bind(source,name,raw.length,proposed.created,hash).run();r=await get(db,source);
  }
  // Same exact source can retry after lost R2/D1 acknowledgement; original
  // receipt is immutable, even when the member changes the local filename.
  if(!r||r.state!=='staging'||r.bytes!==raw.length||await receiptSHA(r)!==r.receipt_sha)return send({message:'Upload state changed'},409);
  // Existing orphan bytes may be adopted only because this authorized request
  // supplied the identical full PDF hash; never reclassify a queue row.
  await bucket.put('scores/'+source,raw,{onlyIf:{etagDoesNotMatch:'*'},httpMetadata:{contentType:'application/pdf'}});
  await verifiedObject(env,r);
  const key=hex(crypto.getRandomValues(new Uint8Array(32)));
  // Atomically admit existing legacy queue row and independently scoped receipt.
  // If a concurrent unrelated writer owns the id, its key cannot match.
  await db.batch([
   db.prepare("INSERT OR IGNORE INTO score_queue(id,name,created,status,job_key) SELECT source,filename,created,'Queued',? FROM member_upload_receipts WHERE source=? AND state='staging' AND receipt_sha=?").bind(key,source,r.receipt_sha),
   db.prepare("UPDATE member_upload_receipts SET state='queued' WHERE source=? AND state='staging' AND receipt_sha=? AND EXISTS(SELECT 1 FROM score_queue WHERE id=? AND job_key=? AND status='Queued')").bind(source,r.receipt_sha,source,key)
  ]);
  r=await get(db,source);old=await queued(db,source);if(!r||r.state!=='queued'||!old||old.name!==r.filename)return send({message:'Upload needs reconciliation'},409);
  return send({ok:true,state:'queued',duplicate:old.job_key!==key},old.job_key===key?201:200);
 }catch{return send({message:'Upload unavailable; exact staged receipt retained'},503)}
}
async function allowed(req,env){const m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('Authorization')||''),secret=env.UEBEN_UPLOAD_INTAKE_SECRET;if(!m||!HEX.test(secret||'')||[env.UEBEN_MEMBER_RATE_KEY,env.CHOIR_ACCESS,env.CHOIR_UPLOAD,env.CHOIR_UNWRAP].includes(secret))return false;const k=await crypto.subtle.importKey('raw',crypto.getRandomValues(new Uint8Array(32)),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);const mac=await crypto.subtle.sign('HMAC',k,enc.encode(secret));return crypto.subtle.verify('HMAC',k,mac,enc.encode(m[1]));}
/** Dedicated machine role, no browser CORS, exact immutable source receipt. */
export async function uploadIntake(req,env,{localSynthetic=false,hosted=false}={}){
 const headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex'};const send=(d,s=200)=>Response.json(d,{status:s,headers});
 const u=new URL(req.url);let expected;try{const x=new URL(env.UEBEN_UPLOAD_INTAKE_ORIGIN||env.UEBEN_MEMBER_API_ORIGIN);if(x.username||x.password||x.pathname!=='/'||x.search||x.hash||!['https:','http:'].includes(x.protocol)||x.protocol==='http:'&&!['127.0.0.1','localhost'].includes(x.hostname))return send({},403);expected=x.origin}catch{return send({},403)}
 if((!(localSynthetic&&env.UEBEN_MEMBER_API_MODE==='synthetic-local')&&!(!localSynthetic&&hostedAllowed(req,env,hosted)))||u.origin!==expected||u.pathname!=='/worker-upload-intake'||!await allowed(req,env)||req.headers.has('Origin'))return send({},403);
 const action=u.searchParams.get('action'),id=u.searchParams.get('source');
 try{
  if(req.method==='GET'&&action==='list'&&u.searchParams.size===1){const rows=await env.DB.prepare("SELECT r.*,q.job_key AS queue_capability FROM member_upload_receipts r JOIN score_queue q ON q.id=r.source AND q.status='Queued' WHERE r.state='queued' ORDER BY r.created,r.source LIMIT 32").all();const out=[];for(const r of rows.results){if(await receiptSHA(r)!==r.receipt_sha||!HEX.test(r.queue_capability||''))return send({},409);out.push({...receipt(r),receipt_sha:r.receipt_sha,queue_capability:r.queue_capability});}return send({format:'ueben-upload-intake-list-1',uploads:out});}
  if(!HEX.test(id||'')||u.searchParams.size!==2)return send({},400);
  const r=await get(env.DB,id);if(!r||!['queued','admitted'].includes(r.state)||await receiptSHA(r)!==r.receipt_sha||req.headers.get('X-Upload-Receipt-SHA256')!==r.receipt_sha)return send({},404);
  const q=await queued(env.DB,id);if(!q||q.name!==r.filename||!['Queued','Published'].includes(q.status))return send({},409);
  if(req.method==='GET'&&action==='read'){
   if(q.status!=='Queued')return send({},409);const bytes=await verifiedObject(env,r);return new Response(bytes,{headers:{...headers,'Content-Type':'application/pdf','X-Upload-Receipt-SHA256':r.receipt_sha,'X-Source-SHA256':id}});
  }
  if(req.method==='POST'&&action==='ack'){
   const raw=await bounded(req,1024),d=JSON.parse(new TextDecoder().decode(raw));if(!exact(d,['format','source_sha','receipt_sha','job_id'])||d.format!=='ueben-upload-admitted-1'||d.source_sha!==id||d.receipt_sha!==r.receipt_sha||!HEX.test(d.job_id))return send({},400);
   // Ack gives no rendering or publication authority; exact original queue
   // remains Queued. A competing admitted job is a conflict, not overwritten.
   await env.DB.prepare("UPDATE member_upload_receipts SET state='admitted',job_id=? WHERE source=? AND receipt_sha=? AND state='queued'").bind(d.job_id,id,r.receipt_sha).run();const now=await get(env.DB,id);if(now.state!=='admitted'||now.job_id!==d.job_id)return send({},409);return send({ok:true,state:'admitted',source_sha:id,receipt_sha:r.receipt_sha,job_id:d.job_id});
  }
  return send({},405);
 }catch{return send({},503)}
}
