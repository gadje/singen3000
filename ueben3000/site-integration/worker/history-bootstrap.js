// Separate owner-private, encrypted one-time metadata history handoff.
// The service never receives source PDFs, file names or Drive IDs in plaintext.
import {HEX,sha,readExact} from './split-storage.js';
const MAX=4*1024*1024,FMT='ueben-history-bootstrap-envelope-1',B64=/^[A-Za-z0-9+/]+={0,2}$/,enc=new TextEncoder();
export const BOOTSTRAP_DDL=`CREATE TABLE IF NOT EXISTS history_bootstrap (
 id TEXT PRIMARY KEY,envelope_sha TEXT NOT NULL,state TEXT NOT NULL CHECK(state IN ('offered','consumed')),
 created INTEGER NOT NULL
)`;
async function role(req,env){
 const a=env.UEBEN_HISTORY_DOT_SECRET,b=env.UEBEN_HISTORY_WORKER_SECRET,m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'');
 const other=[env.UEBEN_PUBLISH_SECRET,env.UEBEN_SOURCE_REGISTER_SECRET,env.UEBEN_REVIEW_WORKER_SECRET,env.UEBEN_REVIEW_DOT_SECRET,env.UEBEN_REVISION_SECRET];
 if(!HEX.test(a||'')||!HEX.test(b||'')||a===b||other.includes(a)||other.includes(b)||!m)return null;
 const key=async x=>crypto.subtle.importKey('raw',enc.encode(x),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);const msg=enc.encode(FMT),sig=await crypto.subtle.sign('HMAC',await key(m[1]),msg);
 if(await crypto.subtle.verify('HMAC',await key(a),sig,msg))return 'dot';if(await crypto.subtle.verify('HMAC',await key(b),sig,msg))return 'worker';return null;
}
async function bounded(req){
 if(req.headers.get('content-type')!=='application/json'||!req.body||Number(req.headers.get('content-length'))>MAX)return null;
 const r=req.body.getReader(),parts=[];let n=0;while(true){const {value,done}=await r.read();if(done)break;n+=value.length;if(n>MAX){await r.cancel();return null;}parts.push(value);}const out=new Uint8Array(n);let i=0;for(const p of parts){out.set(p,i);i+=p.length;}return out;
}
function envelope(raw,id){
 try{const x=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));return Object.keys(x).sort().join(',')==='ciphertext,format,id,nonce,wrapped_key'&&x.format===FMT&&x.id===id&&typeof x.wrapped_key==='string'&&x.wrapped_key.length>=512&&x.wrapped_key.length<=2048&&B64.test(x.wrapped_key)&&typeof x.nonce==='string'&&x.nonce.length===16&&B64.test(x.nonce)&&typeof x.ciphertext==='string'&&x.ciphertext.length>=24&&x.ciphertext.length%4===0&&B64.test(x.ciphertext);}catch{return false;}
}
export async function historyBootstrap(req,env){
 const hdr={'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'},send=(x,status=200)=>Response.json(x,{status,headers:hdr}),fail=(message,status)=>send({message},status);
 const who=await role(req,env);if(!who)return fail('Unauthorized',401);const db=env.DB,bucket=env.BUCKET;if(!db||!bucket)return fail('Unavailable',503);
 const q=new URL(req.url).searchParams,a=q.get('action'),id=q.get('id');
 if(a==='pending'&&req.method==='GET'){if(who!=='worker')return fail('Forbidden',403);return send({offers:(await db.prepare("SELECT id,envelope_sha FROM history_bootstrap WHERE state='offered' ORDER BY created LIMIT 2").all()).results});}
 if(!HEX.test(id||''))return fail('Invalid transfer identity',400);
 const lookup=()=>db.prepare('SELECT id,envelope_sha,state FROM history_bootstrap WHERE id=?').bind(id).first();let row=await lookup();
 if(a==='status'&&req.method==='GET')return row?send(row):fail('Unknown transfer',404);
 const key=h=>'history-bootstrap/'+id+'/'+h;
 const read=async h=>{try{const raw=await readExact(await bucket.get(key(h)),MAX);return await sha(raw)===h?raw:null;}catch{return null;}};
 if(a==='fetch'&&req.method==='GET'){
  if(who!=='worker')return fail('Forbidden',403);if(!row)return fail('Unknown transfer',404);const data=await read(row.envelope_sha);return data?new Response(data,{headers:{...hdr,'Content-Type':'application/json','X-Bootstrap-SHA256':row.envelope_sha}}):fail('Envelope unavailable',409);
 }
 if(req.method!=='POST'||!['offer','ack'].includes(a))return fail('Unsupported',405);
 if((a==='offer'&&who!=='dot')||(a==='ack'&&who!=='worker'))return fail('Forbidden',403);
 const h=req.headers.get('X-Bootstrap-SHA256')||'';if(!HEX.test(h))return fail('Invalid envelope digest',400);
 if(a==='ack'){
  if(!row||row.envelope_sha!==h)return fail('Transfer scope differs',409);
  await db.prepare("UPDATE history_bootstrap SET state='consumed' WHERE id=? AND envelope_sha=? AND state='offered'").bind(id,h).run();row=await lookup();return row?.state==='consumed'&&row.envelope_sha===h?send(row):fail('State changed',409);
 }
 const raw=await bounded(req);if(!raw||!envelope(raw,id)||await sha(raw)!==h)return fail('Invalid encrypted envelope',400);
 if(row)return row.envelope_sha===h&&await read(h)?send(row):fail('Different transfer already exists',409);
 const put=await bucket.put(key(h),raw,{onlyIf:{etagDoesNotMatch:'*'},httpMetadata:{contentType:'application/json'}});if(!put&&!await read(h))return fail('Stored envelope differs',409);
 await db.prepare("INSERT OR IGNORE INTO history_bootstrap VALUES(?,?,'offered',?)").bind(id,h,Date.now()).run();row=await lookup();return row?.envelope_sha===h?send(row,201):fail('Transfer identity conflict',409);
}
