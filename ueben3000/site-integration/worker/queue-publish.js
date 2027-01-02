// Proposed protected queue-to-library bridge. Not deployed. Both existing upload
// admin scope and the exact per-score job capability must be present.
import {valid} from './queue.js';
import {checkPiece} from './pieces.js';
const MAX=22*1024*1024;
const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
async function sha(raw){return hex(await crypto.subtle.digest('SHA-256',raw));}
async function boundedBody(req){
 if(!req.body||Number(req.headers.get('content-length'))>MAX)return null;
 const reader=req.body.getReader(), chunks=[]; let size=0;
 while(true){const {done,value}=await reader.read();if(done)break;size+=value.length;if(size>MAX){await reader.cancel();return null;}chunks.push(value);}
 const raw=new Uint8Array(size);let offset=0;for(const c of chunks){raw.set(c,offset);offset+=c.length;}
 return raw;
}
export async function queuePublish(req,env,headers={}){
 const send=(data,status=200)=>Response.json(data,{headers,status});
 const error=(message,status)=>send({message},status);
 if(req.method!=='POST')return error('Unsupported request',405);
 if(req.headers.get('content-type')!=='application/json')return error('Expected player JSON',415);
 const token=(req.headers.get('authorization')||'').replace(/^Bearer /,'');
 const key=req.headers.get('x-score-job-key')||'';
 if(!await valid(token,env,'upload')||!/^[a-f0-9]{64}$/.test(key))return error('Unauthorized',401);
 const db=env.DB,bucket=env.BUCKET;if(!db||!bucket)return error('Storage unavailable',503);
 const row=await db.prepare('SELECT id,status,note FROM score_queue WHERE job_key=?').bind(key).first();
 if(!row||!['Queued','Publishing'].includes(row.status))return error('Unavailable',404);
 const raw=await boundedBody(req);if(raw===null)return error('The player exceeds 22 MB or is missing',413);
 let d;try{d=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));checkPiece(d);}catch{return error('Invalid player data',400);}
 if(d.sha256!==row.id)return error('Player does not match queued source',409);
 if(!await bucket.head('scores/'+row.id))return error('Source score unavailable',409);
 const hash=await sha(raw), marker='publish:'+hash, path='players/'+row.id;
 if(row.status==='Queued'){
  // Respect outstanding review notes/flags. Never replace an already published object.
  if(row.note||await bucket.head(path))return error('Existing review note or player; resolve manually',409);
  const claim=await db.prepare("UPDATE score_queue SET status='Publishing',note=? WHERE id=? AND job_key=? AND status='Queued' AND (note IS NULL OR note='')").bind(marker,row.id,key).run();
  if(claim.meta.changes!==1)return error('Queue state changed; inspect it first',409);
 }else if(row.note!==marker){return error('Different player was previously claimed; resolve manually',409);}
 // We are now bound to exactly one approved payload. An interrupted write can be
 // resumed only with these same bytes and the original capabilities. Existing
 // /score-job mutations cannot change a Publishing row (CAS patch in queue.js).
 const meta={title:d.title,composer:d.composer,parts:String(d.voices.length),seconds:String(Math.round(d.starts.at(-1))),bpm:String(d.bpm)};
 const result=await bucket.put(path,raw,{onlyIf:{etagDoesNotMatch:'*'},customMetadata:meta,httpMetadata:{contentType:'application/json'}});
 if(!result){
  const previous=await bucket.get(path);
  if(!previous||previous.size!==raw.length||await sha(await previous.arrayBuffer())!==hash)return error('Conflicting existing player; resolve manually',409);
 }
 // R2 and D1 are separate systems. If this final CAS fails after R2 success,
 // the previously approved object is already visible behind the existing listen
 // gate. Keep the claim for explicit idempotent recovery; do not auto-overwrite.
 const done=await db.prepare("UPDATE score_queue SET status='Published',note=?,job_key=NULL WHERE id=? AND job_key=? AND status='Publishing' AND note=?").bind('Standalone renderer: verified player package',row.id,key,marker).run();
 if(done.meta.changes!==1)return error('Player write may have succeeded; inspect queue and library before retry',409);
 return send({ok:true,sha256:row.id,payload_sha256:hash},201);
}
