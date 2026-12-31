import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';
import {mkdtemp,writeFile,readFile,rm} from 'node:fs/promises';
import {tmpdir} from 'node:os';
import {join,resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
import {ticket} from '../worker/queue.js';
const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
const sha=b=>createHash('sha256').update(b).digest('hex');
const invoke=(cmd,args,opts={})=>new Promise((res,rej)=>{const c=spawn(cmd,args,{...opts,stdio:'pipe'});let out='',err='';c.stdout.on('data',x=>out+=x);c.stderr.on('data',x=>err+=x);c.on('error',rej);c.on('close',code=>code===0?res(out):rej(Error(cmd+' exited '+code+' '+err.slice(-500))));});
const run=process.env.UEBEN_RUN_MINIFLARE==='1';
test('real local D1/R2 and HTTP split publishing, >22MiB legacy transport', {skip:!run,timeout:120000},async()=>{
 const {Miniflare}=await import('miniflare');const folder=await mkdtemp(join(tmpdir(),'ueben-split-local-'));
 const secret=randomBytes(32).toString('hex'),jobKey=randomBytes(32).toString('hex');
 const env={UEBEN_PUBLISH_SECRET:secret,CHOIR_UNWRAP:'fixture-listen-only',CHOIR_UPLOAD:'fixture-upload'};
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:join(root,'site-integration/tests/split-fixture-entry.mjs'),host:'127.0.0.1',compatibilityDate:'2025-01-01',bindings:env,d1Databases:{DB:'fixture-db'},r2Buckets:{BUCKET:'fixture-bucket'}});
 try{
  const db=await mf.getD1Database('DB'),bucket=await mf.getR2Bucket('BUCKET');
  await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY, name TEXT, created INTEGER, status TEXT, note TEXT, job_key TEXT)').run();
  const source=Buffer.from('%PDF-1.0\nTechnical fixture\n%%EOF'),id=sha(source);
  await bucket.put('scores/'+id,source);await db.prepare("INSERT INTO score_queue VALUES (?,?,?,'Queued',NULL,?)").bind(id,'synthetic.pdf',1,jobKey).run();
  const voices=['S1','S2','A1','A2','T1','T2','B1','B2'],audio=[];
  // Synthetic 206s test tones, not music from a third-party score; 96 kbps
  // raw stem bytes fit individually but old base64 container exceeds 22 MiB.
  for(let i=0;i<voices.length;i++){
   const file=join(folder,'part-'+i+'.mp3');
   await invoke('ffmpeg',['-nostdin','-v','error','-f','lavfi','-i','sine=frequency='+(220+i*37)+':duration=206','-ac','1','-ar','44100','-c:a','libmp3lame','-b:a','96k',file]);
   const b=await readFile(file);audio.push({part:i,bytes:b.length,sha256:sha(b)});
  }
  const metadata={format:'Singen3000-1',sha256:id,title:'Synthetic transport fixture',composer:'Technical test',bpm:60,voices,starts:[0,206],printedBars:[1],music:voices.map((_,i)=>[0,206,i,[48+i]]),marks:[[1,.8],[2,.8]],scores:[['iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf5kAAAAASUVORK5CYII=',[0,1]]]};
  const raw=Buffer.from(JSON.stringify({format:'UEBEN-SPLIT-1',metadata,audio})),hash=sha(raw);
  assert.ok(audio.reduce((n,a)=>n+Math.ceil(a.bytes/3)*4,raw.length)>22*1024*1024);
  await writeFile(join(folder,'manifest.json'),raw);await writeFile(join(folder,'receipt.json'),JSON.stringify({format:'ueben-player-receipt-split-1',status:'Prepared, not published',distribution_permission_confirmed:true,mp3_bitrate_kbps:96,payload_sha256:hash,size_bytes:raw.length,source_sha256:id,audio}));
  const auth={Authorization:'Bearer '+secret,'X-Source-SHA256':id,'X-Package-SHA256':hash,'X-Score-Job-Key':jobKey};
  const publish=(action,body,more={})=>mf.dispatchFetch('http://localhost/render-publish?action='+action,{method:'POST',headers:{...auth,'content-type':'application/json',...more},body});
  const listen='Bearer '+await ticket(env,'listen');
  const get=()=>mf.dispatchFetch('http://localhost/pieces?id='+id,{headers:{Authorization:listen}});
  assert.equal((await publish('begin',raw,{Authorization:listen})).status,401);
  assert.equal((await publish('begin',raw,{'X-Score-Job-Key':'a'.repeat(64)})).status,404);
  assert.equal((await publish('begin',raw)).status,200);
  assert.equal((await get()).status,404);
  assert.equal((await publish('finalize','')).status,409);
  assert.equal((await publish('audio&part=0',Buffer.alloc(audio[0].bytes),{'content-type':'audio/mpeg'})).status,400);
  const local=(await mf.ready).toString().replace('http://localhost','http://127.0.0.1');
  const clientEnv={...process.env,UEBEN_PUBLISH_ORIGIN:local,UEBEN_PUBLISH_SECRET:secret,UEBEN_SCORE_JOB_KEY:jobKey};
  // Simulate D1 final commit failure after all R2 audio + pointer stored.
  await db.prepare("CREATE TRIGGER fixture_fail BEFORE UPDATE OF status ON score_queue WHEN NEW.status='Published' BEGIN SELECT RAISE(ABORT,'fixture interrupted'); END;").run();
  await assert.rejects(invoke('python',[join(root,'publish_split.py'),'--package',folder,'--publish','--local-test'],{env:clientEnv}));
  assert.equal((await get()).status,404,'Half-finalized object must remain invisible');
  const state=await db.prepare('SELECT status,job_key FROM score_queue WHERE id=?').bind(id).first();assert.equal(state.status,'Publishing');assert.equal(state.job_key,jobKey);
  await db.prepare('DROP TRIGGER fixture_fail').run();
  await invoke('python',[join(root,'publish_split.py'),'--package',folder,'--publish','--local-test'],{env:clientEnv});
  assert.equal((await db.prepare('SELECT status,job_key FROM score_queue WHERE id=?').bind(id).first()).status,'Published');
  assert.equal((await db.prepare('SELECT job_key FROM score_queue WHERE id=?').bind(id).first()).job_key,null);
  assert.equal((await mf.dispatchFetch('http://localhost/pieces?id='+id)).status,401);
  const d=await (await get()).json();assert.deepEqual({...d,audio:undefined},{...metadata,audio:undefined});
  for(let i=0;i<voices.length;i++)assert.equal(sha(Buffer.from(d.audio[i],'base64')),audio[i].sha256);
  const items=await (await mf.dispatchFetch('http://localhost/pieces',{headers:{Authorization:listen}})).json();
  assert.equal(items.length,1);assert.equal(items[0].id,id);assert.ok(!('storage' in items[0]));assert.ok(!('packageHash' in items[0]));
  await invoke('python',[join(root,'publish_split.py'),'--package',folder,'--publish','--local-test'],{env:clientEnv});
  assert.equal((await bucket.list({prefix:'players/'})).objects.length,1);
  console.log('Verified 8 exact 96kbps stems; legacy payload bytes',JSON.stringify(d).length);
 }finally{await mf.dispose();await rm(folder,{recursive:true,force:true});}
});
