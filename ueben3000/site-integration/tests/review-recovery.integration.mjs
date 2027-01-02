import {test} from 'node:test';
import assert from 'node:assert/strict';
import {generateKeyPairSync,randomBytes,createHash} from 'node:crypto';
import {Miniflare} from 'miniflare';
import {spawn} from 'node:child_process';
import {fileURLToPath} from 'node:url';
import {resolve,dirname} from 'node:path';
import {REVIEW_DDL} from '../worker/review-relay.js';
import {RECOVERY_DDL} from '../worker/review-recovery.js';
test('exact owner-signed immutable recovery through actual HTTP and durable worker',async()=>{
 const {privateKey,publicKey}=generateKeyPairSync('ed25519'),owner=publicKey.export({type:'spki',format:'der'});
 const worker=randomBytes(32).toString('hex'),dot=randomBytes(32).toString('hex'),deployment=randomBytes(32).toString('hex');
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./recovery-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'recovery-db'},r2Buckets:{BUCKET:'recovery-bucket'},bindings:{UEBEN_REVIEW_WORKER_SECRET:worker,UEBEN_REVIEW_DOT_SECRET:dot,UEBEN_RECOVERY_MODE:'synthetic-local',UEBEN_RECOVERY_OWNER_SPKI:owner.toString('base64'),UEBEN_RECOVERY_OWNER_SHA:createHash('sha256').update(owner).digest('hex'),UEBEN_RECOVERY_DEPLOYMENT_SHA:deployment}});
 try{
  const db=await mf.getD1Database('DB');await db.prepare(REVIEW_DDL).run();await db.prepare(RECOVERY_DDL).run();
  const origin=(await mf.ready).toString().replace('http://localhost','http://127.0.0.1'),root=resolve(dirname(fileURLToPath(import.meta.url)),'../..');
  await new Promise((ok,fail)=>{
   const child=spawn('python',[resolve(root,'tests/recovery_remote_fixture.py')],{cwd:root,env:{...process.env,PYTHONPATH:root+':'+resolve(root,'tests'),UEBEN_TEST_RELAY:origin,UEBEN_TEST_WORKER:worker,UEBEN_TEST_DOT:dot,UEBEN_TEST_DEPLOYMENT:deployment,UEBEN_TEST_OWNER_PRIVATE:privateKey.export({type:'pkcs8',format:'pem'}).toString()},stdio:'pipe'});
   let err='';child.stderr.on('data',x=>err+=x);child.on('error',fail);child.on('close',code=>code===0?ok():fail(Error('Recovery Python fixture failed: '+err.slice(-2000))));
  });
  const result=await db.prepare('SELECT version FROM review_recovery_versions ORDER BY version').all();assert.deepEqual(result.results,[{version:1},{version:2}]);
  const original=await db.prepare('SELECT state,correction_sha FROM review_relay').first();assert.deepEqual(original,{state:'withdrawn',correction_sha:null});
 }finally{await mf.dispose()}
});
