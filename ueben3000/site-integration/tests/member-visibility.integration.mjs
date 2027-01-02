import {test} from 'node:test';import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';import {Miniflare} from 'miniflare';import {fileURLToPath} from 'node:url';
import {MEMBER_DDL} from '../worker/member-api.js';import {SLOT_DDL} from '../worker/revision-publish.js';import {VISIBILITY_DDL} from '../worker/member-visibility.js';import {manifestPath,stemPath} from '../worker/split-storage.js';
const sha=x=>createHash('sha256').update(x).digest('hex');
test('member visibility retains last verified immutable player through failure, atomic approval, rollback and withdrawal',async()=>{
 const front='https://pages.example.invalid',back='https://backend.example.invalid',secret=randomBytes(32).toString('hex');
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./member-visibility-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'visibility-db'},r2Buckets:{BUCKET:'visibility-bucket'},bindings:{UEBEN_MEMBER_FRONTEND_ORIGIN:front,UEBEN_MEMBER_API_ORIGIN:back,UEBEN_MEMBER_API_MODE:'synthetic-local',UEBEN_MEMBER_VISIBILITY_MODE:'synthetic-local',UEBEN_MEMBER_STABLE_SLOT:'1',UEBEN_REVISION_ENABLED:'1',UEBEN_MEMBER_RATE_KEY:randomBytes(32).toString('hex'),UEBEN_MEMBER_APPROVAL_SECRET:secret,UEBEN_MEMBER_TTL_MS:'600000',UEBEN_MEMBER_RATE_LIMIT:'5',CHOIR_ACCESS:'synthetic-member-only',CHOIR_UPLOAD:'synthetic-upload-only',CHOIR_UNWRAP:'synthetic-internal-signing-secret'}});
 try{
  const db=await mf.getD1Database('DB'),bucket=await mf.getR2Bucket('BUCKET');
  for(const sql of [...MEMBER_DDL,...VISIBILITY_DDL,SLOT_DDL])await db.prepare(sql).run();
  await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY, name TEXT, created INTEGER, status TEXT, note TEXT, job_key TEXT)').run();
  const id=sha('original synthetic technical source'),fixture=(title,byte)=>{
   const bytes=Buffer.concat([Buffer.from('ID3'),Buffer.alloc(100,byte)]);const metadata={format:'Singen3000-1',sha256:id,title,composer:'Technical byte fixture',bpm:60,voices:['S'],starts:[0,1],printedBars:[1],music:[[0,1,0,[60]]],marks:[[1,.8],[2,.8]],scores:[['iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf5kAAAAASUVORK5CYII=',[0,1]]]};const raw=Buffer.from(JSON.stringify({format:'UEBEN-SPLIT-1',metadata,audio:[{part:0,bytes:bytes.length,sha256:sha(bytes)}]}));return {raw,hash:sha(raw),bytes,metadata};
  };
  const old=fixture('Original technical fixture',65),next=fixture('Updated technical fixture',66);
  for(const p of [old,next])await bucket.put(manifestPath(id,p.hash),p.raw);
  await bucket.put(stemPath(id,old.hash,0),old.bytes);await bucket.put('players/'+id,old.raw,{customMetadata:{storage:'split-v1',packageHash:old.hash}});
  await db.prepare("INSERT INTO score_queue VALUES(?,?,0,'Published',NULL,NULL)").bind(id,'original technical fixture.pdf').run();
  const queueBefore=await db.prepare('SELECT * FROM score_queue').first();
  const login=await mf.dispatchFetch(back+'/v1/session',{method:'POST',headers:{Origin:front,'Content-Type':'application/json'},body:JSON.stringify({password:'synthetic-member-only'})});const {listen}=await login.json();
  const piece=()=>mf.dispatchFetch(back+'/v1/piece?id='+id,{headers:{Origin:front,Authorization:'Bearer '+listen}});
  const catalogue=()=>mf.dispatchFetch(back+'/v1/catalogue',{headers:{Origin:front,Authorization:'Bearer '+listen}});
  const approve=(p,previous_proof)=>({format:'ueben-member-visibility-proof-1',source:id,package:p.hash,rights_sha:sha('fixture rights '+p.hash),stage_player_sha:sha('fixture preview '+p.hash),publication_sha:sha('fixture publication '+p.hash),readback_sha:sha('fixture readback '+p.hash),origin:back,previous_proof,distribution_permission:true});
  const send=(a,b,token=secret,origin=null)=>mf.dispatchFetch(back+'/member-visibility?action='+a,{method:'POST',headers:{Authorization:'Bearer '+token,'Content-Type':'application/json',...(origin?{Origin:origin}:{})},body:JSON.stringify(b)});
  const status=()=>mf.dispatchFetch(back+'/member-visibility?action=status&source='+id,{headers:{Authorization:'Bearer '+secret}});
  const a=approve(old,null);assert.equal((await piece()).status,404);assert.deepEqual((await (await catalogue()).json()).pieces,[]);
  assert.equal((await send('approve',a,listen)).status,401);assert.equal((await send('approve',a,secret,front)).status,403);assert.equal((await send('approve',{...a,distribution_permission:false})).status,400);
  const oldResp=await send('approve',a);assert.equal(oldResp.status,201);const oldReceipt=await oldResp.json();assert.equal(oldReceipt.package,old.hash);assert.equal((await (await status()).json()).proof_sha,oldReceipt.proof_sha);assert.deepEqual(await(await send('approve',a)).json(),oldReceipt);assert.equal((await(await piece()).json()).title,old.metadata.title);
  // Canonical revision changes, but member-visible slot remains the old
  // separately approved immutable package until activation succeeds.
  await db.prepare('INSERT INTO player_slots VALUES(?,?,1,NULL,NULL)').bind(id,next.hash).run();
  const b=approve(next,oldReceipt.proof_sha);
  assert.equal((await(await piece()).json()).title,old.metadata.title);assert.equal((await send('approve',b)).status,503);assert.equal((await(await piece()).json()).title,old.metadata.title);
  await bucket.put(stemPath(id,next.hash,0),next.bytes);
  await db.prepare("CREATE TRIGGER fail_member_switch BEFORE UPDATE ON member_visible_slots BEGIN SELECT RAISE(ABORT,'interrupted'); END").run();
  assert.equal((await send('approve',b)).status,503);assert.equal((await db.prepare('SELECT COUNT(*) AS n FROM member_visibility_proofs').first()).n,1);
  assert.equal((await(await piece()).json()).title,old.metadata.title);await db.prepare('DROP TRIGGER fail_member_switch').run();
  const nextResp=await send('approve',b);assert.equal(nextResp.status,201);const nextReceipt=await nextResp.json();assert.equal(nextReceipt.package,next.hash);assert.equal(nextReceipt.generation,1);assert.equal((await(await status()).json()).proof_sha,nextReceipt.proof_sha);
  const actual=await(await piece()).json();assert.equal(actual.title,next.metadata.title);assert.equal(sha(Buffer.from(actual.audio[0],'base64')),sha(next.bytes));assert.equal((await send('approve',a)).status,409);
  const rb={format:'ueben-member-visibility-rollback-1',source:id,active_proof:nextReceipt.proof_sha,previous_proof:oldReceipt.proof_sha,failed_readback_sha:sha('synthetic failed member readback'),origin:back};
  const rollback=await(await send('rollback',rb)).json();assert.equal(rollback.package,old.hash);assert.equal(rollback.generation,2);assert.equal((await(await status()).json()).proof_sha,oldReceipt.proof_sha);assert.deepEqual(await(await send('rollback',rb)).json(),rollback);assert.equal((await(await piece()).json()).title,old.metadata.title);
  const w={format:'ueben-member-visibility-withdrawal-1',source:id,active_proof:oldReceipt.proof_sha,revocation_sha:sha('synthetic revocation'),origin:back};const withdrawal=await(await send('withdraw',w)).json();
  assert.equal(withdrawal.enabled,false);assert.equal((await piece()).status,404);assert.deepEqual((await(await catalogue()).json()).pieces,[]);assert.deepEqual(await(await send('withdraw',w)).json(),withdrawal);assert.deepEqual(await db.prepare('SELECT * FROM score_queue').first(),queueBefore);
 }finally{await mf.dispose()}
});
