// Private encrypted relay; the web worker never sees notes, crops, lyrics or
// correction plaintext. Distinct worker and Dot service tokens are required.
const HEX=/^[0-9a-f]{64}$/;
const B64=/^[A-Za-z0-9+/]+={0,2}$/;
const MAX=16*1024*1024;
const enc=new TextEncoder();
const hash=async b=>[...new Uint8Array(await crypto.subtle.digest('SHA-256',b))].map(x=>x.toString(16).padStart(2,'0')).join('');
export const REVIEW_DDL=`CREATE TABLE IF NOT EXISTS review_relay (
 id TEXT PRIMARY KEY, evidence_sha TEXT NOT NULL, correction_sha TEXT,
 state TEXT NOT NULL CHECK(state IN ('pending','corrected','consumed','withdrawn')),
 created INTEGER NOT NULL
)`;
export async function role(req,env){
 const a=env.UEBEN_REVIEW_WORKER_SECRET,b=env.UEBEN_REVIEW_DOT_SECRET;
 const m=/^Bearer ([0-9a-f]{64})$/.exec(req.headers.get('authorization')||'');
 if(!HEX.test(a||'')||!HEX.test(b||'')||a===b||!m)return null;
 const msg=enc.encode('ueben-review-relay-v1');
 const key=async x=>crypto.subtle.importKey('raw',enc.encode(x),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);
 const sig=await crypto.subtle.sign('HMAC',await key(m[1]),msg);
 if(await crypto.subtle.verify('HMAC',await key(a),sig,msg))return 'worker';
 if(await crypto.subtle.verify('HMAC',await key(b),sig,msg))return 'dot';
 return null;
}
export async function bounded(req){
 if(req.headers.get('content-type')!=='application/json'||!req.body||Number(req.headers.get('content-length'))>MAX)return null;
 const reader=req.body.getReader(),chunks=[];let total=0;
 while(true){const {done,value}=await reader.read();if(done)break;total+=value.length;
 if(total>MAX){await reader.cancel();return null;}chunks.push(value);}
 if(!total)return null;
 const raw=new Uint8Array(total);let n=0;for(const c of chunks){raw.set(c,n);n+=c.length;}return raw;
}
export function envelope(raw,id,kind){
 try{
  const v=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));
  return v&&Object.keys(v).sort().join(',')==='ciphertext,format,id,kind,nonce,wrapped_key'&&
   v.format==='ueben-review-envelope-1'&&v.id===id&&v.kind===kind&&
   typeof v.wrapped_key==='string'&&v.wrapped_key.length>=512&&v.wrapped_key.length<=2048&&B64.test(v.wrapped_key)&&
   typeof v.nonce==='string'&&v.nonce.length===16&&B64.test(v.nonce)&&
   typeof v.ciphertext==='string'&&v.ciphertext.length>=24&&v.ciphertext.length%4===0&&B64.test(v.ciphertext);
 }catch{return false;}
}
const path=(id,kind,digest)=>'review-relay/'+id+'/'+kind+'/'+digest;
async function read(bucket,k,digest){
 const o=await bucket.get(k);
 if(!o||o.size>MAX)return null;
 const raw=new Uint8Array(await o.arrayBuffer());return await hash(raw)===digest?raw:null;
}
async function put(bucket,k,raw,digest){
 const result=await bucket.put(k,raw,{onlyIf:{etagDoesNotMatch:'*'},httpMetadata:{contentType:'application/json'}});
 return !!result||!!await read(bucket,k,digest);
}
export async function reviewRelay(req,env){
 const headers={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'};
 const send=(data,status=200)=>Response.json(data,{headers,status});
 const fail=(message,status)=>send({message},status);
 const who=await role(req,env);if(!who)return fail('Unauthorized',401);
 const db=env.DB,bucket=env.BUCKET;
 if(!db||!bucket)return fail('Unavailable',503);
 const q=new URL(req.url).searchParams;
 const action=q.get('action'),id=q.get('id')||'',method=req.method;
 if(action==='pending'&&method==='GET'){
  if(who!=='dot')return fail('Forbidden',403);
  const rows=await db.prepare("SELECT id,evidence_sha FROM review_relay WHERE state='pending' ORDER BY created,id LIMIT 100").all();
  return send({reviews:rows.results});
 }
 if(!HEX.test(id))return fail('Invalid review identity',400);
 const get=()=>db.prepare('SELECT id,evidence_sha,correction_sha,state FROM review_relay WHERE id=?').bind(id).first();
 let row=await get();
 if(action==='status'&&method==='GET')return row?send(row):fail('Not found',404);
 if(action==='evidence'&&method==='GET'||action==='correction'&&method==='GET'){
  const kind=action;
  if((kind==='evidence'&&who!=='dot')||(kind==='correction'&&who!=='worker'))return fail('Forbidden',403);
  const sha=row?.[kind+'_sha'];if(!sha)return fail('Not found',404);
  const raw=await read(bucket,path(id,kind,sha),sha);
  if(!raw)return fail('Stored evidence unavailable',409);
  return new Response(raw,{headers:{...headers,'Content-Type':'application/json','X-Review-SHA256':sha}});
 }
 if(method!=='POST'||!['offer','correct','consume','withdraw'].includes(action))return fail('Unsupported',405);
 if((action==='correct'&&who!=='dot')||(action!=='correct'&&who!=='worker'))return fail('Forbidden',403);
 const digest=req.headers.get('X-Review-SHA256')||'';
 if(!HEX.test(digest))return fail('Invalid digest',400);
 if(action==='withdraw'){
  if(!row||row.evidence_sha!==digest||!['pending','withdrawn'].includes(row.state))return fail('Review cannot be withdrawn',409);
  if(row.state==='pending'){
   await db.prepare("UPDATE review_relay SET state='withdrawn' WHERE id=? AND evidence_sha=? AND state='pending'").bind(id,digest).run();
   row=await get();
  }
  return row?.state==='withdrawn'&&row.evidence_sha===digest?send(row):fail('State changed',409);
 }
 if(action==='consume'){
  if(!row||row.correction_sha!==digest||!['corrected','consumed'].includes(row.state))return fail('Correction not available',409);
  if(row.state==='corrected'){
   await db.prepare("UPDATE review_relay SET state='consumed' WHERE id=? AND correction_sha=? AND state='corrected'").bind(id,digest).run();
   row=await get();
  }
  return row?.state==='consumed'&&row.correction_sha===digest?send(row):fail('State changed',409);
 }
 const kind=action==='offer'?'evidence':'correction';
 const raw=await bounded(req);
 if(!raw||await hash(raw)!==digest||!envelope(raw,id,kind))return fail('Invalid encrypted envelope',400);
 if(action==='offer'){
  if(row)return row.evidence_sha===digest&&!!await read(bucket,path(id,kind,digest),digest)?send(row):fail('Different evidence already registered',409);
  if(!await put(bucket,path(id,kind,digest),raw,digest))return fail('Conflicting evidence bytes',409);
  await db.prepare("INSERT OR IGNORE INTO review_relay(id,evidence_sha,state,created) VALUES(?,?,'pending',?)").bind(id,digest,Date.now()).run();
  row=await get();
  return row?.evidence_sha===digest?send(row,201):fail('Review identity conflict',409);
 }
 if(!row)return fail('No review',404);
 if(row.correction_sha)return row.correction_sha===digest&&!!await read(bucket,path(id,kind,digest),digest)?send(row):fail('Different correction already registered',409);
 if(row.state!=='pending')return fail('Review unavailable',409);
 if(!await put(bucket,path(id,kind,digest),raw,digest))return fail('Conflicting correction bytes',409);
 await db.prepare("UPDATE review_relay SET state='corrected',correction_sha=? WHERE id=? AND state='pending' AND correction_sha IS NULL").bind(digest,id).run();
 row=await get();
 return row?.correction_sha===digest?send(row):fail('Correction conflict',409);
}
