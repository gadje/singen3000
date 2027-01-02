// Server-to-server admission of a source already validated by the private
// controller. This route does not authenticate Drive owners or confer rights.
import {HEX,sha} from './split-storage.js';
const enc=new TextEncoder(),MAX=20*1024*1024;
async function authorized(req,env){
 const m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||''),secret=env.UEBEN_SOURCE_REGISTER_SECRET;
 if(!m||!HEX.test(secret||'')||[env.UEBEN_PUBLISH_SECRET,env.UEBEN_REVIEW_WORKER_SECRET,env.UEBEN_REVIEW_DOT_SECRET].includes(secret))return false;
 const key=async x=>crypto.subtle.importKey('raw',enc.encode(x),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);
 const msg=enc.encode('ueben-source-register-v1');
 return crypto.subtle.verify('HMAC',await key(secret),await crypto.subtle.sign('HMAC',await key(m[1]),msg),msg);
}
async function read(req){
 if(!req.body||Number(req.headers.get('content-length'))>MAX)return null;
 const reader=req.body.getReader(),chunks=[];let total=0;
 while(true){const {value,done}=await reader.read();if(done)break;total+=value.length;if(total>MAX){await reader.cancel();return null;}chunks.push(value);}
 const raw=new Uint8Array(total);let n=0;for(const c of chunks){raw.set(c,n);n+=c.length;}return raw;
}
export async function registerSource(req,env){
 const response=(data,status=200)=>Response.json(data,{status,headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}});
 const fail=(message,status)=>response({message},status);
 if(!await authorized(req,env))return fail('Unauthorized',401);
 if(!env.DB||!env.BUCKET)return fail('Unavailable',503);
 if(req.method!=='POST'||req.headers.get('content-type')!=='application/pdf')return fail('Invalid request',415);
 const id=req.headers.get('x-source-sha256')||'',key=req.headers.get('x-score-job-key')||'';
 let name;try{name=decodeURIComponent(req.headers.get('x-name')||'').trim();}catch{return fail('Invalid source filename',400);}
 if(!HEX.test(id)||!HEX.test(key)||!name||name.length>200||!/^.+\.pdf$/i.test(name)||/[\\/\x00-\x1f]/.test(name))return fail('Invalid source identity',400);
 const raw=await read(req),dec=new TextDecoder();
 if(!raw||!dec.decode(raw.slice(0,8)).startsWith('%PDF-')||!dec.decode(raw.slice(-2048)).includes('%%EOF')||await sha(raw)!==id)return fail('Source content mismatch',400);
 const db=env.DB,bucket=env.BUCKET,path='scores/'+id;
 const lookup=()=>db.prepare('SELECT id,name,status,job_key FROM score_queue WHERE id=?').bind(id).first();
 const existing=await lookup();
 if(existing&&(existing.status!=='Queued'||existing.job_key!==key||existing.name!==name)||await bucket.head('players/'+id))return fail('Existing source or player needs reconciliation',409);
 const put=await bucket.put(path,raw,{onlyIf:{etagDoesNotMatch:'*'},httpMetadata:{contentType:'application/pdf'}});
 if(!put){const obj=await bucket.get(path);if(!obj||obj.size!==raw.length||await sha(await obj.arrayBuffer())!==id)return fail('Stored source conflict',409);}
 await db.prepare("INSERT OR IGNORE INTO score_queue (id,name,created,status,job_key) VALUES (?,?,?,'Queued',?)").bind(id,name,Date.now(),key).run();
 const row=await lookup();
 if(!row||row.status!=='Queued'||row.job_key!==key||row.name!==name||await bucket.head('players/'+id))return fail('Queue changed; reconcile',409);
 return response({ok:true,id,state:'Queued'},existing?200:201);
}
