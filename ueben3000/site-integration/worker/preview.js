// Isolated private preview; never creates or updates a live player pointer.
import {checkMetadata} from './pieces.js';
import {HEX,MANIFEST_MAX,STEM_MAX,sha,readExact,checkDescriptors} from './split-storage.js';
const enc=new TextEncoder(),key=(s,usage)=>crypto.subtle.importKey('raw',enc.encode(s),{name:'HMAC',hash:'SHA-256'},false,usage);
const base=(s,p)=>'private-preview/'+s+'/'+p+'/';
const validSecret=s=>typeof s==='string'&&HEX.test(s);
function roles(env){
 const a=env.UEBEN_PREVIEW_WRITE_SECRET,b=env.UEBEN_PREVIEW_READ_SECRET;
 return validSecret(a)&&validSecret(b)&&a!==b&&![env.UEBEN_PUBLISH_SECRET,env.UEBEN_REVISION_SECRET,env.UEBEN_SOURCE_REGISTER_SECRET,env.UEBEN_REVIEW_WORKER_SECRET,env.UEBEN_REVIEW_DOT_SECRET,env.UEBEN_HISTORY_DOT_SECRET,env.UEBEN_HISTORY_WORKER_SECRET].some(s=>s===a||s===b);
}
const token=req=>(req.headers.get('authorization')||'').replace(/^Bearer /,'');
async function writer(req,env){
 const t=token(req);if(!validSecret(t))return false;
 const msg=enc.encode('ueben-preview-write-v1');
 return crypto.subtle.verify('HMAC',await key(env.UEBEN_PREVIEW_WRITE_SECRET,['verify']),await crypto.subtle.sign('HMAC',await key(t,['sign']),msg),msg);
}
async function reader(req,env,s,p){
 const m=/^(\d{13})\.([0-9a-f]{64})$/.exec(token(req));if(!m)return false;
 const expiry=Number(m[1]);if(expiry<=Date.now()||expiry>Date.now()+600000)return false;
 return crypto.subtle.verify('HMAC',await key(env.UEBEN_PREVIEW_READ_SECRET,['verify']),Uint8Array.from(m[2].match(/../g),v=>parseInt(v,16)),enc.encode('preview-v1:'+s+':'+p+':'+m[1]));
}
async function bounded(req,max){
 if(!req.body||Number(req.headers.get('content-length'))>max)throw Error('Size');
 const r=req.body.getReader(),chunks=[];let n=0;
 while(true){const {done,value}=await r.read();if(done)break;n+=value.length;if(n>max){await r.cancel();throw Error('Size');}chunks.push(value);}
 const raw=new Uint8Array(n);let i=0;for(const c of chunks){raw.set(c,i);i+=c.length;}return raw;
}
async function immutable(b,path,raw,h){
 const result=await b.put(path,raw,{onlyIf:{etagDoesNotMatch:'*'}});if(result)return;
 const old=await readExact(await b.get(path),raw.length);if(old.length!==raw.length||await sha(old)!==h)throw Error('Conflict');
}
function decode(raw,s){
 const d=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));checkDescriptors(d);checkMetadata(d.metadata);if(d.metadata.sha256!==s)throw Error('Scope');return d;
}
const mp3=raw=>raw.length>=64&&(raw[0]===73&&raw[1]===68&&raw[2]===51||raw[0]===255&&(raw[1]&224)===224);
export const PREVIEW_HEADERS={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex','Content-Security-Policy':"default-src 'none'; script-src 'self'; style-src 'self'; connect-src 'self'; img-src data:; media-src blob:; frame-ancestors 'none'; base-uri 'none'; form-action 'none'"};
export async function preview(req,env){
 const send=(data,status=200)=>Response.json(data,{status,headers:PREVIEW_HEADERS}),fail=(status)=>send({message:'Preview unavailable'},status);
 if(env.UEBEN_PREVIEW_ENABLED!=='1'||!roles(env)||!env.BUCKET)return fail(404);
 const url=new URL(req.url),a=url.searchParams.get('action'),s=req.headers.get('x-source-sha256')||'',p=req.headers.get('x-package-sha256')||'';
 if(!HEX.test(s)||!HEX.test(p))return fail(400);
 const b=env.BUCKET,path=base(s,p),part=url.searchParams.get('part');
 const receipt=state=>send({ok:true,state,source:s,package:p});
 const manifest=async()=>{const raw=await readExact(await b.get(path+'manifest.json'),MANIFEST_MAX);if(await sha(raw)!==p)throw Error('Manifest');return [raw,decode(raw,s)];};
 const stem=async d=>{const raw=await readExact(await b.get(path+'audio/'+d.part),STEM_MAX);if(raw.length!==d.bytes||!mp3(raw)||await sha(raw)!==d.sha256)throw Error('Stem');return raw;};
 const ready=async()=>{const obj=await b.get(path+'ready');if(!obj)return false;const raw=await readExact(obj,64);return new TextDecoder().decode(raw)===p;};
 try{
  if(req.method==='GET'&&['manifest','stem'].includes(a)){
   if(!await reader(req,env,s,p))return fail(401);
   if(!await ready())return fail(409);
   const [raw,d]=await manifest();
   if(a==='manifest')return new Response(raw,{headers:{...PREVIEW_HEADERS,'Content-Type':'application/json'}});
   if(!/^\d{1,2}$/.test(part||'')||!d.audio[Number(part)])return fail(400);
   return new Response(await stem(d.audio[Number(part)]),{headers:{...PREVIEW_HEADERS,'Content-Type':'audio/mpeg'}});
  }
  if(!await writer(req,env))return fail(401);
  if(req.method==='GET'&&a==='status')return receipt(await ready()?'ready':await b.head(path+'manifest.json')?'staging':'missing');
  if(req.method!=='POST'||!['begin','audio','finalize'].includes(a))return fail(405);
  if(a==='begin'){
   if(req.headers.get('content-type')!=='application/json')return fail(415);
   const raw=await bounded(req,MANIFEST_MAX);if(await sha(raw)!==p)return fail(400);decode(raw,s);await immutable(b,path+'manifest.json',raw,p);return receipt(await ready()?'ready':'staging');
  }
  const [,d]=await manifest();
  if(a==='audio'){
   if(req.headers.get('content-type')!=='audio/mpeg'||!/^\d{1,2}$/.test(part||'')||!d.audio[Number(part)])return fail(400);
   const desc=d.audio[Number(part)],raw=await bounded(req,Math.min(STEM_MAX,desc.bytes));
   if(raw.length!==desc.bytes||!mp3(raw)||await sha(raw)!==desc.sha256)return fail(400);
   await immutable(b,path+'audio/'+desc.part,raw,desc.sha256);return send({ok:true,part:desc.part,sha256:desc.sha256});
  }
  for(const desc of d.audio)await stem(desc);
  const marker=enc.encode(p);await immutable(b,path+'ready',marker,await sha(marker));return receipt('ready');
 }catch{return fail(409);}
}
