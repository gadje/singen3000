// Private publisher capability + exact per-score queue capability. Does not
// expose choir/upload passwords and does not permit replacing published items.
import {checkMetadata} from './pieces.js';
import {HEX,MANIFEST_MAX,STEM_MAX,sha,checkDescriptors,readExact,readManifest,stemPath,manifestPath} from './split-storage.js';
const enc=new TextEncoder();
async function authorized(req,env){
 const secret=env.UEBEN_PUBLISH_SECRET,token=(req.headers.get('authorization')||'').replace(/^Bearer /,'');
 if(typeof secret!=='string'||!HEX.test(secret)||!HEX.test(token))return false;
 const key=await crypto.subtle.importKey('raw',enc.encode(secret),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);
 const other=await crypto.subtle.importKey('raw',enc.encode(token),{name:'HMAC',hash:'SHA-256'},false,['sign']);
 const msg=enc.encode('ueben-split-publisher-v1');
 return crypto.subtle.verify('HMAC',key,await crypto.subtle.sign('HMAC',other,msg),msg);
}
async function bounded(req,max){
 if(!req.body||Number(req.headers.get('content-length'))>max)return null;
 const reader=req.body.getReader(),chunks=[];let total=0;
 while(true){const {done,value}=await reader.read();if(done)break;total+=value.length;if(total>max){await reader.cancel();return null;}chunks.push(value);}
 const raw=new Uint8Array(total);let n=0;for(const c of chunks){raw.set(c,n);n+=c.length;}return raw;
}
async function same(bucket,path,raw,hash,meta={}){
 const obj=await bucket.put(path,raw,{onlyIf:{etagDoesNotMatch:'*'},customMetadata:meta,httpMetadata:{contentType:meta.storage?'application/json':'application/octet-stream'}});
 if(obj)return true;
 const previous=await bucket.get(path);
 return !!previous&&previous.size===raw.length&&await sha(await previous.arrayBuffer())===hash&&Object.entries(meta).every(([k,v])=>previous.customMetadata?.[k]===v);
}
const mp3=raw=>raw.length>=64&&(raw[0]===73&&raw[1]===68&&raw[2]===51||raw[0]===255&&(raw[1]&224)===224);
export async function splitPublish(req,env,headers={}){
 const send=(data,status=200)=>Response.json(data,{headers,status});
 const error=(message,status)=>send({message},status);
 if(!await authorized(req,env))return error('Unauthorized',401);
 const db=env.DB,bucket=env.BUCKET;if(!db||!bucket)return error('Storage unavailable',503);
 const action=new URL(req.url).searchParams.get('action'),id=req.headers.get('x-source-sha256')||'',hash=req.headers.get('x-package-sha256')||'',key=req.headers.get('x-score-job-key')||'';
 if(!HEX.test(id)||!HEX.test(hash))return error('Invalid source or package identity',400);
 const marker='split:'+hash,manifest=manifestPath(id,hash),player='players/'+id;
 // The separately scoped service credential can check the exact immutable
 // package receipt after the one-time queued-score key has been cleared.
 if(req.method==='GET'&&action==='status'){
  const row=await db.prepare('SELECT id,status,note FROM score_queue WHERE id=?').bind(id).first();
  const obj=await bucket.head(player);
  if(row?.status==='Published'&&obj?.customMetadata?.storage==='split-v1'&&obj.customMetadata.packageHash===hash)return send({ok:true,state:'Published',sha256:id,payload_sha256:hash});
  if(row?.status==='Publishing'&&row.note===marker)return send({ok:true,state:'Publishing',sha256:id,payload_sha256:hash});
  if(row?.status==='Queued'&&!row.note&&!obj)return send({ok:true,state:'Queued',sha256:id,payload_sha256:hash});
  return error('No matching publication receipt',409);
 }
 if(req.method!=='POST'||!['begin','audio','finalize'].includes(action))return error('Unsupported request',405);
 if(!HEX.test(key))return error('Unauthorized',401);
 const row=await db.prepare('SELECT id,status,note FROM score_queue WHERE job_key=?').bind(key).first();
 if(!row||row.id!==id||!['Queued','Publishing'].includes(row.status))return error('Unavailable',404);
 if(!await bucket.head('scores/'+id))return error('Source score unavailable',409);
 if(action==='begin'){
  if(req.headers.get('content-type')!=='application/json')return error('Expected manifest JSON',415);
  const raw=await bounded(req,MANIFEST_MAX);if(raw===null)return error('Manifest missing or oversized',413);
  let d;try{if(await sha(raw)!==hash)throw Error();d=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));checkDescriptors(d);checkMetadata(d.metadata);if(d.metadata.sha256!==id)throw Error();}catch{return error('Invalid or mismatched split manifest',400);}
  if(row.status==='Queued'){
   if(row.note||await bucket.head(player))return error('Existing player or review note',409);
   const claim=await db.prepare("UPDATE score_queue SET status='Publishing',note=? WHERE id=? AND job_key=? AND status='Queued' AND (note IS NULL OR note='')").bind(marker,id,key).run();
   if(claim.meta.changes!==1)return error('Queue state changed',409);
  }else if(row.note!==marker)return error('Different player was claimed',409);
  if(!await same(bucket,manifest,raw,hash))return error('Conflicting manifest',409);
  return send({ok:true,state:'Publishing',sha256:id,payload_sha256:hash});
 }
 if(row.status!=='Publishing'||row.note!==marker)return error('Begin publication first',409);
 const manifestObj=await bucket.get(manifest);let d;
 try{d=await readManifest(manifestObj,id,hash);checkMetadata(d.metadata);}catch{return error('Matching manifest unavailable',409);}
 if(action==='audio'){
  if(req.headers.get('content-type')!=='audio/mpeg')return error('Expected MP3 stem',415);
  const index=new URL(req.url).searchParams.get('part');if(!/^\d{1,2}$/.test(index||''))return error('Invalid part',400);
  const i=Number(index),desc=d.audio[i];if(!desc)return error('Invalid part',400);
  const raw=await bounded(req,Math.min(STEM_MAX,desc.bytes));if(raw===null)return error('Stem missing or oversized',413);
  if(raw.length!==desc.bytes||!mp3(raw)||await sha(raw)!==desc.sha256)return error('Stem hash, format or size mismatch',400);
  if(!await same(bucket,stemPath(id,hash,i),raw,desc.sha256,{sha256:desc.sha256}))return error('Conflicting stem',409);
  return send({ok:true,part:i,sha256:desc.sha256});
 }
 // Check exact actual bytes of every immutable object before exposing a pointer.
 for(let i=0;i<d.audio.length;i++){
  try{const desc=d.audio[i],raw=await readExact(await bucket.get(stemPath(id,hash,i)),STEM_MAX);if(raw.length!==desc.bytes||!mp3(raw)||await sha(raw)!==desc.sha256)throw Error();}
  catch{return error('Required stem missing or invalid',409);}
 }
 const raw=await readExact(await bucket.get(manifest),MANIFEST_MAX);
 if(await sha(raw)!==hash)return error('Manifest changed',409);
 const meta={title:d.metadata.title,composer:d.metadata.composer,parts:String(d.metadata.voices.length),seconds:String(Math.round(d.metadata.starts.at(-1))),bpm:String(d.metadata.bpm),storage:'split-v1',packageHash:hash};
 if(!await same(bucket,player,raw,hash,meta))return error('Conflicting published object',409);
 const done=await db.prepare("UPDATE score_queue SET status='Published',note=?,job_key=NULL WHERE id=? AND job_key=? AND status='Publishing' AND note=?").bind('Standalone renderer: verified split player',id,key,marker).run();
 if(done.meta.changes!==1)return error('Player stored; resume exact finalization',409);
 return send({ok:true,state:'Published',sha256:id,payload_sha256:hash},201);
}
