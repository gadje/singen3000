import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';
import {Miniflare} from 'miniflare';
import {fileURLToPath} from 'node:url';
import {spawn} from 'node:child_process';
import {resolve,dirname} from 'node:path';
import {BOOTSTRAP_DDL} from '../worker/history-bootstrap.js';
const secret=()=>randomBytes(32).toString('hex'),sha=b=>createHash('sha256').update(b).digest('hex');
test('private history sealed transport, role isolation and lost receipt',async()=>{
 const dot=secret(),worker=secret(),review=secret();const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./history-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'history-db'},r2Buckets:{BUCKET:'history-bucket'},bindings:{UEBEN_HISTORY_DOT_SECRET:dot,UEBEN_HISTORY_WORKER_SECRET:worker,UEBEN_REVIEW_WORKER_SECRET:review}});
 try{
 const db=await mf.getD1Database('DB');await db.prepare(BOOTSTRAP_DDL).run();const id=secret(),envelope=()=>JSON.stringify({format:'ueben-history-bootstrap-envelope-1',id,wrapped_key:randomBytes(384).toString('base64'),nonce:randomBytes(12).toString('base64'),ciphertext:randomBytes(80).toString('base64')});const e=envelope();
 const post=(action,body,token,h=sha(body))=>mf.dispatchFetch('http://localhost/history-bootstrap?action='+action+'&id='+id,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json','X-Bootstrap-SHA256':h},body});
 const get=(action,token)=>mf.dispatchFetch('http://localhost/history-bootstrap?action='+action+'&id='+id,{headers:{Authorization:'Bearer '+token}});
 assert.equal((await post('offer',e,review)).status,401);assert.equal((await post('offer',e,worker)).status,403);assert.equal((await post('offer',JSON.stringify({seed:'plaintext'}),dot)).status,400);
 await db.prepare("CREATE TRIGGER stop_entry BEFORE INSERT ON history_bootstrap BEGIN SELECT RAISE(ABORT,'interrupted'); END").run();assert.equal((await post('offer',e,dot)).status,500);await db.prepare('DROP TRIGGER stop_entry').run();
 assert.equal((await post('offer',e,dot)).status,201);assert.equal((await post('offer',e,dot)).status,200);assert.equal((await post('offer',envelope(),dot)).status,409);assert.equal((await get('fetch',dot)).status,403);
 assert.equal(await (await get('fetch',worker)).text(),e);assert.equal((await post('ack','',dot,sha(e))).status,403);assert.equal((await post('ack','',worker,secret())).status,409);assert.equal((await post('ack','',worker,sha(e))).status,200);assert.equal((await post('ack','',worker,sha(e))).status,200);
 const origin=(await mf.ready).toString().replace('http://localhost','http://127.0.0.1');const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
 await new Promise((ok,fail)=>{const p=spawn('python',[resolve(root,'tests/history_remote_fixture.py')],{env:{...process.env,PYTHONPATH:root,UEBEN_TEST_HISTORY_RELAY:origin,UEBEN_TEST_HISTORY_DOT:dot,UEBEN_TEST_HISTORY_WORKER:worker},stdio:'pipe'});let err='';p.stderr.on('data',x=>err+=x);p.on('close',code=>code===0?ok():fail(Error(err)));p.on('error',fail);});
 }finally{await mf.dispose()}
});
