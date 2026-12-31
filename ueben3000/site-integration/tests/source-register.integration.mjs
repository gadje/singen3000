import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';
import {Miniflare} from 'miniflare';
import {fileURLToPath} from 'node:url';
const secret=()=>randomBytes(32).toString('hex'),sha=b=>createHash('sha256').update(b).digest('hex');
test('private exact source upload, retry interrupted D1 insert, immutable published guard',async()=>{
 const registration=secret(),publish=secret(),key=secret();
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./source-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'source-db'},r2Buckets:{BUCKET:'source-bucket'},bindings:{UEBEN_SOURCE_REGISTER_SECRET:registration,UEBEN_PUBLISH_SECRET:publish}});
 try{
 const db=await mf.getD1Database('DB'),bucket=await mf.getR2Bucket('BUCKET');
 await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY, name TEXT NOT NULL, created INTEGER NOT NULL, status TEXT NOT NULL, note TEXT, job_key TEXT)').run();
 const pdf=new TextEncoder().encode('%PDF-1.0\nOriginal nonmusical source transport fixture\n%%EOF'),id=sha(pdf);
 const post=(auth=registration,k=key,h=id,body=pdf)=>mf.dispatchFetch('http://localhost/source-register',{method:'POST',headers:{Authorization:'Bearer '+auth,'Content-Type':'application/pdf','X-Source-SHA256':h,'X-Score-Job-Key':k,'X-Name':'original.pdf'},body});
 assert.equal((await post(publish)).status,401);assert.equal((await post(registration,key,secret())).status,400);
 await db.prepare("CREATE TRIGGER interrupt BEFORE INSERT ON score_queue BEGIN SELECT RAISE(ABORT,'interrupted'); END").run();
 assert.equal((await post()).status,500);assert.equal(await db.prepare('SELECT id FROM score_queue').first(),null);assert.equal(sha(new Uint8Array(await (await bucket.get('scores/'+id)).arrayBuffer())),id);
 await db.prepare('DROP TRIGGER interrupt').run();assert.equal((await post()).status,201);assert.equal((await post()).status,200);assert.equal((await post(registration,secret())).status,409);
 await db.prepare("UPDATE score_queue SET status='Published',job_key=NULL WHERE id=?").bind(id).run();await bucket.put('players/'+id,'unchanged');
 assert.equal((await post()).status,409);assert.equal(await (await bucket.get('players/'+id)).text(),'unchanged');
 }finally{await mf.dispose()}
});
