// Refresh already-published split players. Separate from first publication.
// D1 monotonic generation CAS atomically selects one immutable R2 package.
import {checkMetadata} from './pieces.js';
import {HEX,MANIFEST_MAX,STEM_MAX,sha,readExact,readManifest,stemPath,manifestPath,checkDescriptors} from './split-storage.js';
const enc=new TextEncoder();
export const SLOT_DDL=`CREATE TABLE IF NOT EXISTS player_slots (
 source TEXT PRIMARY KEY, package_hash TEXT NOT NULL, generation INTEGER NOT NULL,
 last_revision TEXT, operation TEXT
)`;
export const REVISION_DDL=`CREATE TABLE IF NOT EXISTS player_refresh (
 revision TEXT PRIMARY KEY, source TEXT NOT NULL, previous_hash TEXT NOT NULL,
 candidate_hash TEXT NOT NULL, previous_generation INTEGER NOT NULL,
 state TEXT NOT NULL CHECK(state IN ('staging','published','rolled_back'))
)`;
const mp3=raw=>raw.length>=64&&(raw[0]===73&&raw[1]===68&&raw[2]===51||raw[0]===255&&(raw[1]&224)===224);
async function allowed(req,env){
 const s=env.UEBEN_REVISION_SECRET,m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'');
 if(!HEX.test(s||'')||!m||[env.UEBEN_PUBLISH_SECRET,env.UEBEN_SOURCE_REGISTER_SECRET,env.UEBEN_REVIEW_WORKER_SECRET,env.UEBEN_REVIEW_DOT_SECRET].includes(s))return false;
 const key=async x=>crypto.subtle.importKey('raw',enc.encode(x),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);
 const msg=enc.encode('ueben-player-refresh-v1');return crypto.subtle.verify('HMAC',await key(s),await crypto.subtle.sign('HMAC',await key(m[1]),msg),msg);
}
async function bounded(req,max){
 if(!req.body||Number(req.headers.get('content-length'))>max)return null;
 const r=req.body.getReader(),parts=[];let n=0;while(true){const {value,done}=await r.read();if(done)break;n+=value.length;if(n>max){await r.cancel();return null;}parts.push(value);}
 const raw=new Uint8Array(n);let i=0;for(const p of parts){raw.set(p,i);i+=p.length;}return raw;
}
async function immutable(b,k,raw,hash,customMetadata={}){
 const put=await b.put(k,raw,{onlyIf:{etagDoesNotMatch:'*'},customMetadata});if(put)return true;
 const obj=await b.get(k);return !!obj&&obj.size===raw.length&&await sha(await obj.arrayBuffer())===hash&&Object.entries(customMetadata).every(([k,v])=>obj.customMetadata?.[k]===v);
}
async function completePackage(bucket,id,hash){
 const obj=await bucket.get(manifestPath(id,hash)),d=await readManifest(obj,id,hash);checkMetadata(d.metadata);
 for(let i=0;i<d.audio.length;i++){
  const desc=d.audio[i],raw=await readExact(await bucket.get(stemPath(id,hash,i)),STEM_MAX);
  if(raw.length!==desc.bytes||!mp3(raw)||await sha(raw)!==desc.sha256)throw Error('Required stem invalid');
 }
 return {d,raw:await readExact(await bucket.get(manifestPath(id,hash)),MANIFEST_MAX)};
}
export async function revisionPublish(req,env){
 const send=(data,status=200)=>Response.json(data,{status,headers:{'Cache-Control':'no-store','X-Content-Type-Options':'nosniff'}}),fail=(message,status)=>send({message},status);
 if(!await allowed(req,env))return fail('Unauthorized',401);
 if(env.UEBEN_REVISION_ENABLED!=='1')return fail('Revision reader not enabled',503);
 const db=env.DB,bucket=env.BUCKET;if(!db||!bucket)return fail('Unavailable',503);
 const id=req.headers.get('x-source-sha256')||'',prev=req.headers.get('x-previous-package')||'',next=req.headers.get('x-package-sha256')||'',rev=req.headers.get('x-refresh-revision')||'';
 if(![id,prev,next,rev].every(x=>HEX.test(x))||prev===next)return fail('Invalid revision identity',400);
 const q=new URL(req.url).searchParams,a=q.get('action'),player='players/'+id;
 const lookup=()=>db.prepare('SELECT * FROM player_refresh WHERE revision=?').bind(rev).first();
 const slot=()=>db.prepare('SELECT * FROM player_slots WHERE source=?').bind(id).first();
 const same=r=>r?.revision===rev&&r.source===id&&r.previous_hash===prev&&r.candidate_hash===next;
 const receipt=state=>send({ok:true,state,source:id,previous:prev,candidate:next,revision:rev});
 const pointer=()=>bucket.get(player);
 const isPointer=async(obj,hash)=>!!obj&&obj.customMetadata?.storage==='split-v1'&&obj.customMetadata.packageHash===hash&&await sha(await readExact(obj,MANIFEST_MAX))===hash;
 let row=await lookup();
 if(req.method==='GET'&&a==='status')return same(row)?receipt(row.state):fail('Unknown refresh',404);
 if(req.method!=='POST'||!['begin','audio','finalize','rollback'].includes(a))return fail('Unsupported action',405);
 if(!await db.prepare("SELECT id FROM score_queue WHERE id=? AND status='Published'").bind(id).first())return fail('No published source',409);
 if(a==='begin'){
  if(req.headers.get('content-type')!=='application/json')return fail('Expected JSON manifest',415);
  const raw=await bounded(req,MANIFEST_MAX);let d;
  try{if(!raw||await sha(raw)!==next)throw Error();d=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));checkDescriptors(d);checkMetadata(d.metadata);if(d.metadata.sha256!==id)throw Error();}catch{return fail('Invalid candidate manifest',400);}
  if(row)return same(row)&&row.state==='staging'&&await immutable(bucket,manifestPath(id,next),raw,next)?receipt('staging'):fail('Existing revision identity or state',409);
  let old=await slot();
  if(!old){
   const first=await pointer();try{if(!await isPointer(first,prev))throw Error();await completePackage(bucket,id,prev);}catch{return fail('Previous exact split player unavailable',409);}
   await db.prepare('INSERT OR IGNORE INTO player_slots VALUES(?,?,0,NULL,NULL)').bind(id,prev).run();old=await slot();
  }
  if(!old||old.package_hash!==prev)return fail('Previous pointer changed',409);
  try{await completePackage(bucket,id,prev);}catch{return fail('Previous immutable package unavailable',409);}
  await db.prepare("INSERT OR IGNORE INTO player_refresh VALUES(?,?,?,?,?,'staging')").bind(rev,id,prev,next,old.generation).run();
  row=await lookup();if(!same(row)||row.state!=='staging'||row.previous_generation!==old.generation)return fail('Refresh claim changed',409);
  return await immutable(bucket,manifestPath(id,next),raw,next)?receipt('staging'):fail('Candidate conflict',409);
 }
 if(!same(row))return fail('Refresh identity changed',409);
 if(a==='audio'){
  if(row.state!=='staging')return fail('Refresh is not staging',409);
  if(req.headers.get('content-type')!=='audio/mpeg')return fail('Expected MP3',415);
  const part=q.get('part');if(!/^\d{1,2}$/.test(part||''))return fail('Invalid part',400);
  let desc;try{const d=await readManifest(await bucket.get(manifestPath(id,next)),id,next);desc=d.audio[Number(part)];if(!desc)throw Error();}catch{return fail('Candidate missing',409);}
  const raw=await bounded(req,Math.min(STEM_MAX,desc.bytes));if(!raw||raw.length!==desc.bytes||!mp3(raw)||await sha(raw)!==desc.sha256)return fail('Invalid stem',400);
  return await immutable(bucket,stemPath(id,next,Number(part)),raw,desc.sha256,{sha256:desc.sha256})?send({ok:true,part:Number(part),sha256:desc.sha256}):fail('Stem conflict',409);
 }
 const rollback=a==='rollback',from=rollback?'published':'staging',done=rollback?'rolled_back':'published',target=rollback?prev:next,prior=rollback?next:prev;
 const generation=row.previous_generation+(rollback?1:0),operation=rollback?'rollback':'publish';
 const exact=old=>old?.package_hash===target&&old.generation===generation+1&&old.last_revision===rev&&old.operation===operation;
 if(row.state===done)return exact(await slot())?receipt(done):fail('Revision no longer current',409);
 if(row.state!==from)return fail('Refresh state conflict',409);
 try{await completePackage(bucket,id,target);if(!rollback)await completePackage(bucket,id,prior);}catch{return fail('Complete previous and candidate packages required',409);}
 // The two statements commit atomically. Monotonic generation prevents ABA
 // even if an old package becomes current again after rollback.
 await db.batch([
  db.prepare(`UPDATE player_slots SET package_hash=?,generation=generation+1,last_revision=?,operation=?
    WHERE source=? AND package_hash=? AND generation=? AND EXISTS(SELECT 1 FROM player_refresh WHERE revision=? AND state=?)`).bind(target,rev,operation,id,prior,generation,rev,from),
  db.prepare(`UPDATE player_refresh SET state=? WHERE revision=? AND state=? AND EXISTS(
    SELECT 1 FROM player_slots WHERE source=? AND package_hash=? AND generation=? AND last_revision=? AND operation=?)`).bind(done,rev,from,id,target,generation+1,rev,operation)
 ]);
 row=await lookup();return same(row)&&row.state===done&&exact(await slot())?receipt(done):fail('Pointer compare-and-swap failed; reconcile',409);
}
