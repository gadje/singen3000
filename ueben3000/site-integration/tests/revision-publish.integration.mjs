import {test} from 'node:test';
import assert from 'node:assert/strict';
import {createHash,randomBytes} from 'node:crypto';
import {Miniflare} from 'miniflare';
import {fileURLToPath} from 'node:url';
import {SLOT_DDL,REVISION_DDL} from '../worker/revision-publish.js';
import {manifestPath,stemPath} from '../worker/split-storage.js';
import {ticket} from '../worker/queue.js';
const secret=()=>randomBytes(32).toString('hex'),sha=b=>createHash('sha256').update(b).digest('hex');
test('atomic revision switch, rollback, stale generation and lost commit response',async()=>{
 const revSecret=secret(),publish=secret(),env={UEBEN_REVISION_ENABLED:'1',UEBEN_REVISION_SECRET:revSecret,UEBEN_PUBLISH_SECRET:publish,CHOIR_UNWRAP:'fixture-listen-only'};
 const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./revision-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'revision-db'},r2Buckets:{BUCKET:'revision-bucket'},bindings:env});
 try{
 const db=await mf.getD1Database('DB'),bucket=await mf.getR2Bucket('BUCKET');await db.prepare(SLOT_DDL).run();await db.prepare(REVISION_DDL).run();await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY,status TEXT)').run();
 const id=sha(Buffer.from('original technical source'));await db.prepare("INSERT INTO score_queue VALUES(?,'Published')").bind(id).run();
 // Produce technical transport byte fixtures; no third-party music.
 const pkg=label=>{const bytes=Buffer.concat([Buffer.from('ID3'),Buffer.alloc(100,label.charCodeAt(0))]);const metadata={format:'Singen3000-1',sha256:id,title:label,composer:'Technical fixture',bpm:60,voices:['S'],starts:[0,1],printedBars:[1],music:[[0,1,0,[60]]],marks:[[1,.8],[2,.8]],scores:[['iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf5kAAAAASUVORK5CYII=',[0,1]]]};const raw=Buffer.from(JSON.stringify({format:'UEBEN-SPLIT-1',metadata,audio:[{part:0,bytes:bytes.length,sha256:sha(bytes)}]}));return {raw,hash:sha(raw),bytes,title:label};};
 const old=pkg('Original'),next=pkg('Replacement'),other=pkg('Other');
 await bucket.put(manifestPath(id,old.hash),old.raw);await bucket.put(stemPath(id,old.hash,0),old.bytes,{customMetadata:{sha256:sha(old.bytes)}});await bucket.put('players/'+id,old.raw,{customMetadata:{storage:'split-v1',packageHash:old.hash,title:old.title}});
 const rev=secret(),rev2=secret();
 const post=(action,p=next,r=rev,prev=old.hash,auth=revSecret)=>mf.dispatchFetch('http://localhost/revision-publish?action='+action,{method:'POST',headers:{Authorization:'Bearer '+auth,'X-Source-SHA256':id,'X-Previous-Package':prev,'X-Package-SHA256':p.hash,'X-Refresh-Revision':r,'Content-Type':action.startsWith('audio')?'audio/mpeg':'application/json'},body:action==='begin'?p.raw:action.startsWith('audio')?p.bytes:''});
 const auth={Authorization:'Bearer '+await ticket(env,'listen')};const get=()=>mf.dispatchFetch('http://localhost/pieces?id='+id,{headers:auth});
 assert.equal((await post('begin',next,rev,old.hash,publish)).status,401);assert.equal((await post('begin')).status,200);assert.equal((await post('begin',other,rev2)).status,200);
 assert.equal((await post('finalize')).status,409);assert.equal((await (await get()).json()).title,old.title);
 assert.equal((await post('audio&part=0')).status,200);assert.equal((await post('audio&part=0',other,rev2)).status,200);
 // Induce a failure inside D1 batch: both the active pointer and row remain old.
 await db.prepare("CREATE TRIGGER stop_finalize BEFORE UPDATE OF state ON player_refresh WHEN NEW.state='published' BEGIN SELECT RAISE(ABORT,'interrupted'); END").run();
 assert.equal((await post('finalize')).status,500);assert.equal((await (await get()).json()).title,old.title);
 await db.prepare('DROP TRIGGER stop_finalize').run();
 assert.equal((await post('finalize')).status,200);assert.equal((await post('finalize')).status,200);const result=await (await get()).json();assert.equal(result.title,next.title);assert.equal(sha(Buffer.from(result.audio[0],'base64')),sha(next.bytes));
 assert.equal((await post('finalize',other,rev2)).status,409);
 assert.equal((await (await mf.dispatchFetch('http://localhost/pieces',{headers:auth})).json())[0].title,next.title);
 assert.equal((await get()).status,200);assert.equal((await mf.dispatchFetch('http://localhost/pieces?id='+id)).status,401);
 await bucket.delete(stemPath(id,next.hash,0)); // rollback must still work when candidate is damaged
 assert.equal((await post('rollback')).status,200);assert.equal((await post('rollback')).status,200);assert.equal((await (await get()).json()).title,old.title);
 assert.equal((await post('finalize',other,rev2)).status,409,'Stale generation must not pass after old content restored');
 assert.equal((await post('begin')).status,409,'Completed revision cannot be replayed');
 assert.equal((await db.prepare('SELECT generation FROM player_slots WHERE source=?').bind(id).first()).generation,2);
 }finally{await mf.dispose()}
});
