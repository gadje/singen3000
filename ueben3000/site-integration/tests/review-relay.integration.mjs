import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';
import {Miniflare} from 'miniflare';
import {spawn} from 'node:child_process';
import {resolve,dirname} from 'node:path';
import {fileURLToPath} from 'node:url';
import {REVIEW_DDL} from '../worker/review-relay.js';
const sha=b=>createHash('sha256').update(b).digest('hex');
const envelope=(id,kind)=>JSON.stringify({format:'ueben-review-envelope-1',id,kind,wrapped_key:randomBytes(384).toString('base64'),nonce:randomBytes(12).toString('base64'),ciphertext:randomBytes(80).toString('base64')});
test('private review relay authorization, immutable storage, retry and acknowledgement',async()=>{
 const worker=randomBytes(32).toString('hex'),dot=randomBytes(32).toString('hex');
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./review-entry.mjs',import.meta.url)),
  compatibilityDate:'2026-07-30',d1Databases:{DB:'review-db'},r2Buckets:{BUCKET:'review-bucket'},
  bindings:{UEBEN_REVIEW_WORKER_SECRET:worker,UEBEN_REVIEW_DOT_SECRET:dot}});
 try{
  const db=await mf.getD1Database('DB');await db.prepare(REVIEW_DDL).run();
  const id='a'.repeat(64),e=envelope(id,'evidence'),c=envelope(id,'correction');
  const get=(action,secret,withId=true)=>mf.dispatchFetch('http://localhost/review?action='+action+(withId?'&id='+id:''),{headers:{Authorization:'Bearer '+secret}});
  const post=(action,body,secret,h=sha(body))=>mf.dispatchFetch('http://localhost/review?action='+action+'&id='+id,{method:'POST',
    headers:{Authorization:'Bearer '+secret,'Content-Type':'application/json','X-Review-SHA256':h},body});
  assert.equal((await get('pending','no',false)).status,401);
  assert.equal((await get('pending',worker,false)).status,403);
  assert.equal((await post('offer',e,dot)).status,403);
  assert.equal((await post('offer','{"plaintext":true}',worker)).status,400);
  assert.equal((await post('offer',e,worker,'b'.repeat(64))).status,400);
  // Interrupt after storing encrypted evidence but before DB registration.
  await db.prepare("CREATE TRIGGER fail_entry BEFORE INSERT ON review_relay BEGIN SELECT RAISE(ABORT,'interrupted'); END").run();
  assert.equal((await post('offer',e,worker)).status,500);
  assert.deepEqual((await (await get('pending',dot,false)).json()).reviews,[]);
  await db.prepare('DROP TRIGGER fail_entry').run();
  assert.equal((await post('offer',e,worker)).status,201);
  assert.equal((await post('offer',e,worker)).status,200);
  assert.equal((await post('offer',envelope(id,'evidence'),worker)).status,409);
  assert.equal((await get('evidence',worker)).status,403);
  assert.equal(await (await get('evidence',dot)).text(),e);
  assert.deepEqual((await (await get('pending',dot,false)).json()).reviews,[{id,evidence_sha:sha(e)}]);
  assert.equal((await post('correct',c,worker)).status,403);
  assert.equal((await post('consume','',worker,sha(c))).status,409);
  assert.equal((await post('correct',c,dot)).status,200);
  assert.equal((await post('correct',c,dot)).status,200);
  assert.equal((await post('correct',envelope(id,'correction'),dot)).status,409);
  assert.deepEqual((await (await get('pending',dot,false)).json()).reviews,[]);
  assert.equal((await get('correction',dot)).status,403);
  assert.equal(await (await get('correction',worker)).text(),c);
  assert.equal((await post('consume','',worker,sha(e))).status,409);
  assert.equal((await post('consume','',worker,sha(c))).status,200);
  assert.equal((await post('consume','',worker,sha(c))).status,200);
  assert.equal((await (await get('status',worker)).json()).state,'consumed');
  const id2='b'.repeat(64),e2=envelope(id2,'evidence');
  const post2=(action,body,secret,h)=>mf.dispatchFetch('http://localhost/review?action='+action+'&id='+id2,
    {method:'POST',headers:{Authorization:'Bearer '+secret,'Content-Type':'application/json','X-Review-SHA256':h},body});
  assert.equal((await post2('offer',e2,worker,sha(e2))).status,201);
  assert.equal((await post2('withdraw','',dot,sha(e2))).status,403);
  assert.equal((await post2('withdraw','',worker,sha(e2))).status,200);
  assert.equal((await post2('withdraw','',worker,sha(e2))).status,200);
  assert.deepEqual((await (await get('pending',dot,false)).json()).reviews,[]);
  const c2=envelope(id2,'correction');
  assert.equal((await post2('correct',c2,dot,sha(c2))).status,409);

  const origin=(await mf.ready).toString().replace('http://localhost','http://127.0.0.1');
  const root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
  await new Promise((ok,fail)=>{
   const child=spawn('python',[resolve(root,'tests/review_remote_fixture.py')],{
    env:{...process.env,PYTHONPATH:root,UEBEN_TEST_RELAY:origin,UEBEN_TEST_WORKER:worker,UEBEN_TEST_DOT:dot},stdio:'pipe'});
   let err='';child.stderr.on('data',x=>err+=x);child.on('error',fail);
   child.on('close',code=>code===0?ok():fail(Error('Private Python integration failed: '+err.slice(-2000))));
  });
 }finally{await mf.dispose();}
});
