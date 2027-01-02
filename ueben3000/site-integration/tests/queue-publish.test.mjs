import {test} from 'node:test';
import assert from 'node:assert/strict';
import {ticket} from '../worker/queue.js';
import {queuePublish} from '../worker/queue-publish.js';
const id='a'.repeat(64), key='b'.repeat(64);
// Pure validator fixture (not real audio, never sent to any Site).
const payload={format:'Singen3000-1',sha256:id,title:'Technical fixture',composer:'Test fixture',bpm:60,voices:['S'],starts:[0,1],printedBars:[1],music:[[0,1,0,[60]]],marks:[[1,.8],[2,.8]],scores:[['iVBORw0KGgo'+'A'.repeat(89),[0,1]]],audio:['SUQz'+'A'.repeat(96)]};
function fake(){
 let row={id,job_key:key,status:'Queued',note:null};const objects=new Map([['scores/'+id,new Uint8Array([0])]]);let failFinish=false;
 const env={CHOIR_UPLOAD:'fake-test-only',CHOIR_UNWRAP:'fake-test-only',DB:{prepare(sql){return {bind(...args){return {async first(){assert.ok(sql.startsWith('SELECT id,status,note'));return row.job_key===args[0]?{...row}:null;},async run(){
  if(sql.includes("SET status='Publishing'")){const [note,i,k]=args;if(row.id!==i||row.job_key!==k||row.status!=='Queued'||row.note)return {meta:{changes:0}};row.status='Publishing';row.note=note;return {meta:{changes:1}};}
  if(sql.includes("SET status='Published'")){const [note,i,k,marker]=args;if(failFinish||row.id!==i||row.job_key!==k||row.status!=='Publishing'||row.note!==marker)return {meta:{changes:0}};row.status='Published';row.note=note;row.job_key=null;return {meta:{changes:1}};}
  throw Error('Unexpected SQL');}};}};}},BUCKET:{async head(k){return objects.has(k)?{size:objects.get(k).length}:null;},async put(k,body,opt){assert.equal(opt.onlyIf.etagDoesNotMatch,'*');if(objects.has(k))return null;objects.set(k,new Uint8Array(body));return {};},async get(k){const b=objects.get(k);return b?{size:b.length,arrayBuffer:async()=>b.buffer.slice(b.byteOffset,b.byteOffset+b.byteLength)}:null;}}};
 return {env,row,objects,setFail(v){failFinish=v;}};
}
async function call(f,d=payload,{scope='upload',jobKey=key,auth=true}={}){return queuePublish(new Request('https://example.invalid/queue-publish',{method:'POST',headers:{'Content-Type':'application/json','Authorization':auth?'Bearer '+await ticket(f.env,scope):'','x-score-job-key':jobKey},body:JSON.stringify(d)}),f.env);}

test('requires both capabilities and upload scope',async()=>{const f=fake();assert.equal((await call(f,payload,{scope:'listen'})).status,401);assert.equal((await call(f,payload,{auth:false})).status,401);assert.equal((await call(f,payload,{jobKey:'c'.repeat(64)})).status,404);assert.equal(f.row.status,'Queued');});
test('rejects mismatched score ID and invalid schema',async()=>{const f=fake();assert.equal((await call(f,{...payload,sha256:'c'.repeat(64)})).status,409);assert.equal((await call(f,{...payload,audio:[]})).status,400);assert.equal(f.row.status,'Queued');});
test('requires source and refuses review notes or existing player',async()=>{const f=fake();f.objects.delete('scores/'+id);assert.equal((await call(f)).status,409);f.objects.set('scores/'+id,new Uint8Array([0]));f.row.note='Outstanding review';assert.equal((await call(f)).status,409);f.row.note=null;f.objects.set('players/'+id,new Uint8Array([1]));assert.equal((await call(f)).status,409);});
test('publishes the matching payload once and clears key',async()=>{const f=fake();const response=await call(f);assert.equal(response.status,201);assert.equal((await response.json()).sha256,id);assert.equal(f.row.status,'Published');assert.equal(f.row.job_key,null);assert.equal(new TextDecoder().decode(f.objects.get('players/'+id)),JSON.stringify(payload));assert.equal((await call(f)).status,404);});
test('after interrupted finalisation only identical bytes can finish',async()=>{const f=fake();f.setFail(true);assert.equal((await call(f)).status,409);assert.equal(f.row.status,'Publishing');assert.ok(f.objects.has('players/'+id));f.setFail(false);assert.equal((await call(f,{...payload,title:'Different'})).status,409);assert.equal((await call(f)).status,201);assert.equal(f.row.status,'Published');});
test('conflicting R2 object during recovery is not overwritten',async()=>{const f=fake();f.setFail(true);await call(f);f.objects.set('players/'+id,new Uint8Array([55]));f.setFail(false);assert.equal((await call(f)).status,409);assert.equal(f.objects.get('players/'+id)[0],55);});

if(process.env.UEBEN_SYNTHETIC_PLAYER||process.env.UEBEN_PRIVATE_TEST_PLAYER){
 test('full private packaged player passes protected mock publication',async()=>{
  const {readFileSync}=await import('node:fs');const d=JSON.parse(readFileSync(process.env.UEBEN_PRIVATE_TEST_PLAYER||process.env.UEBEN_SYNTHETIC_PLAYER,'utf8'));const f=fake();f.row.id=d.sha256;f.objects.set('scores/'+d.sha256,new Uint8Array([0]));const r=await call(f,d);assert.equal(r.status,201);assert.equal(f.row.status,'Published');assert.ok(f.objects.has('players/'+d.sha256));
 });
}
