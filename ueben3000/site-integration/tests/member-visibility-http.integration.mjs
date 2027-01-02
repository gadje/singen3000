/** Actual HTTP stable-member approval with original technical sine only. */
import {test} from 'node:test';import assert from 'node:assert/strict';import http from 'node:http';
import {randomBytes,createHash} from 'node:crypto';import {execFileSync,spawn} from 'node:child_process';
import {Miniflare} from 'miniflare';import {fileURLToPath} from 'node:url';import {resolve,dirname,join} from 'node:path';import {tmpdir} from 'node:os';import {mkdtemp,writeFile,rm} from 'node:fs/promises';
import {MEMBER_DDL} from '../worker/member-api.js';import {VISIBILITY_DDL} from '../worker/member-visibility.js';import {SLOT_DDL} from '../worker/revision-publish.js';import {manifestPath,stemPath} from '../worker/split-storage.js';
const sha=x=>createHash('sha256').update(x).digest('hex');
test('real local HTTP durable approval reconciles lost response then checks private exact technical MP3',async()=>{
 const folder=await mkdtemp(join(tmpdir(),'ueben-member-slot-')),secret=randomBytes(32).toString('hex');let mf,back,front;
 const server=http.createServer(async(req,res)=>{
  try{const u=new URL(req.url,back);if(u.origin!==back)throw Error('Foreign local URI');let body;
   if(req.method==='POST'){let a=[],n=0;for await(const c of req){n+=c.length;if(n>4096)throw Error('Oversize');a.push(c)}body=Buffer.concat(a)}
   const r=await mf.dispatchFetch(u.href,{method:req.method,headers:req.headers,body});res.writeHead(r.status,Object.fromEntries(r.headers));res.end(Buffer.from(await r.arrayBuffer()));
  }catch{res.writeHead(400);res.end()}
 });
 const startServer=()=>new Promise(ok=>server.listen(0,'127.0.0.1',()=>ok('http://127.0.0.1:'+server.address().port)));
 try{
  back=await startServer();front='http://127.0.0.1:'+(server.address().port===8898?8899:8898);
  mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./member-visibility-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'http-visibility-db'},r2Buckets:{BUCKET:'http-visibility-bucket'},bindings:{UEBEN_MEMBER_FRONTEND_ORIGIN:front,UEBEN_MEMBER_API_ORIGIN:back,UEBEN_MEMBER_API_MODE:'synthetic-local',UEBEN_MEMBER_VISIBILITY_MODE:'synthetic-local',UEBEN_MEMBER_STABLE_SLOT:'1',UEBEN_REVISION_ENABLED:'1',UEBEN_MEMBER_RATE_KEY:randomBytes(32).toString('hex'),UEBEN_MEMBER_APPROVAL_SECRET:secret,UEBEN_MEMBER_TTL_MS:'600000',UEBEN_MEMBER_RATE_LIMIT:'5',CHOIR_ACCESS:'synthetic-member-only',CHOIR_UPLOAD:'synthetic-upload-only',CHOIR_UNWRAP:'synthetic-internal-signing-secret'}});
  const db=await mf.getD1Database('DB'),bucket=await mf.getR2Bucket('BUCKET');
  for(const sql of [...MEMBER_DDL,...VISIBILITY_DDL,SLOT_DDL])await db.prepare(sql).run();
  await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY, name TEXT, created INTEGER, status TEXT, note TEXT, job_key TEXT)').run();
  const id='a'.repeat(64),bytes=execFileSync('ffmpeg',['-nostdin','-v','error','-f','lavfi','-i','sine=frequency=440:duration=1','-ac','1','-ar','44100','-c:a','libmp3lame','-b:a','96k','-f','mp3','pipe:1']);
  const metadata={format:'Singen3000-1',sha256:id,title:'Original synthetic technical tone',composer:'Technical fixture',bpm:60,voices:['S'],starts:[0,1],printedBars:[1],music:[[0,1,0,[69]]],marks:[[1,.8],[2,.8]],scores:[['iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf5kAAAAASUVORK5CYII=',[0,1]]]};const raw=Buffer.from(JSON.stringify({format:'UEBEN-SPLIT-1',metadata,audio:[{part:0,bytes:bytes.length,sha256:sha(bytes)}]})),hash=sha(raw);
  await bucket.put(manifestPath(id,hash),raw);await bucket.put(stemPath(id,hash,0),bytes);await bucket.put('players/'+id,raw,{customMetadata:{storage:'split-v1',packageHash:hash}});await db.prepare("INSERT INTO score_queue VALUES(?,?,0,'Published',NULL,NULL)").bind(id,'original technical fixture.pdf').run();
  const p=join(folder,'manifest.json');await writeFile(p,raw);
  const login=await mf.dispatchFetch(back+'/v1/session',{method:'POST',headers:{Origin:front,'Content-Type':'application/json'},body:JSON.stringify({password:'synthetic-member-only'})});const {listen}=await login.json();
  const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
  await new Promise((ok,fail)=>{
   const child=spawn('python',[resolve(root,'tests/member_visibility_remote_fixture.py')],{cwd:root,env:{...process.env,PYTHONPATH:root+':'+resolve(root,'tests'),UEBEN_TEST_BACK:back,UEBEN_TEST_FRONT:front,UEBEN_TEST_APPROVAL:secret,UEBEN_TEST_LISTEN:listen,UEBEN_TEST_MANIFEST:p},stdio:'pipe'});let err='';child.stderr.on('data',x=>err+=x);child.on('error',fail);child.on('close',code=>code===0?ok():fail(Error('Visibility fixture failed: '+err.slice(-2000))));
  });
  const result=await db.prepare('SELECT generation,enabled,package_hash FROM member_visible_slots').first();assert.deepEqual(result,{generation:0,enabled:1,package_hash:hash});assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM member_visibility_proofs').first()).n,1);
 }finally{server.close();if(mf)await mf.dispose();await rm(folder,{recursive:true,force:true})}
});
