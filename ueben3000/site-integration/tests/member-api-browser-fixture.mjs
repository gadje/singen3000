/** Local-only browser test harness for the real D1/R2 member API.
 * Original technical sine transport fixture, no real music/private score.
 */
import http from 'node:http';import {createHash,randomBytes} from 'node:crypto';import {execFileSync} from 'node:child_process';
import {readFileSync,mkdtempSync,rmSync} from 'node:fs';import os from 'node:os';import path from 'node:path';import {fileURLToPath} from 'node:url';
import {Miniflare} from 'miniflare';import {MEMBER_DDL} from '../worker/member-api.js';import {manifestPath,stemPath} from '../worker/split-storage.js';
const sha=x=>createHash('sha256').update(x).digest('hex');let front,back,mf,fullDir,fullTemp;
const id=sha('original synthetic browser fixture'),other=sha('unapproved synthetic browser fixture');
const client=fileURLToPath(new URL('../../pages-staging/protected_client.mjs',import.meta.url));
const mp3=execFileSync('ffmpeg',['-nostdin','-v','error','-f','lavfi','-i','sine=frequency=440:duration=1','-ac','1','-ar','44100','-c:a','libmp3lame','-b:a','96k','-f','mp3','pipe:1']);const stemHash=sha(mp3);
const frontend=http.createServer((req,res)=>{
 if(req.method!=='GET'){res.writeHead(405);res.end();return;}
 if(req.url==='/singen3000/practiceroom/library/client.mjs'){res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(readFileSync(client));return;}
 if(req.url?.startsWith('/singen3000/practiceroom/library-full/')){
  const name=req.url.slice('/singen3000/practiceroom/library-full/'.length)||'index.html';
  const allowed=['index.html','player-frame.html','protected_client.mjs','protected_library.mjs','protected_player_data.mjs','protected_player_frame.mjs','protected_validator.mjs','protected_template.mjs'];
  if(!fullDir||!allowed.includes(name)){res.writeHead(404);res.end();return}
  res.writeHead(200,{'Content-Type':name.endsWith('.mjs')?'text/javascript':'text/html','Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'});res.end(readFileSync(path.join(fullDir,name)));return;
 }
 if(req.url!=='/singen3000/practiceroom/library/'){res.writeHead(404);res.end();return;}
 const html=`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Original synthetic protected player</title><link rel="icon" href="data:,"><h1>Test-only private practice room</h1><form><label>Fixture password<input id="password" type="password" required></label><button>Unlock</button></form><button id="decode">Decode original tone</button><button id="blocked">Try unapproved fixture</button><button id="upload">Upload synthetic PDF</button><button id="lock">Logout</button><p id="status" role="status">Locked</p><pre id="catalogue"></pre><script type="module">
 import {PracticeApi} from './client.mjs';const api=new PracticeApi({origin:${JSON.stringify(back)},localTest:true});const $=id=>document.getElementById(id);let selected=null,ctx=null;document.querySelector('form').onsubmit=async e=>{e.preventDefault();try{const p=$('password').value;$('password').value='';await api.unlock(p);const c=await api.catalogue();selected=c.pieces[0].id;$('catalogue').textContent=JSON.stringify(c);$('status').textContent='Unlocked'}catch{$('status').textContent='Denied'}};
 $('decode').onclick=async()=>{try{ctx??=new AudioContext();await ctx.resume();const d=await api.piece(selected);const bytes=Uint8Array.from(atob(d.audio[0]),x=>x.charCodeAt(0));const hash=Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',bytes)),b=>b.toString(16).padStart(2,'0')).join('');const decoded=await ctx.decodeAudioData(bytes.buffer);$('status').textContent='Decoded '+decoded.duration.toFixed(2)+'s '+hash}catch(e){$('status').textContent='Decode denied'}};
 $('blocked').onclick=async()=>{try{await api.piece(${JSON.stringify(other)});$('status').textContent='Unexpected allowed'}catch{$('status').textContent='Unapproved denied'}};
 $('upload').onclick=async()=>{try{const blob=new Blob(['%PDF-1.0\\nOriginal technical browser fixture\\n%%EOF'],{type:'application/pdf'});await api.uploadScore(blob,'original-synthetic-browser.pdf');const q=await api.uploadQueue();$('status').textContent=q.some(x=>x.name==='original-synthetic-browser.pdf'&&x.status==='Queued')?'Synthetic score queued':'Unexpected queue'}catch{$('status').textContent='Upload denied'}};
 $('lock').onclick=async()=>{try{await api.logout()}finally{selected=null;$('catalogue').textContent='';$('status').textContent='Locked';if(ctx){await ctx.close();ctx=null}}};
 </script>`;
 res.writeHead(200,{'Content-Type':'text/html','Cache-Control':'no-store','Content-Security-Policy':`default-src 'none'; script-src 'self' 'unsafe-inline'; connect-src ${back}; img-src data:; form-action 'none'; base-uri 'none'`});res.end(html);
});
const backend=http.createServer(async(req,res)=>{
 try{const u=new URL(req.url,back);if(u.origin!==back)throw Error('Foreign local URI');let body=undefined;if(req.method==='POST'){let chunks=[],size=0;for await(const c of req){size+=c.length;if(size>2048)throw Error('Oversize local browser fixture');chunks.push(c)}body=Buffer.concat(chunks)}const r=await mf.dispatchFetch(u.href,{method:req.method,headers:req.headers,body});res.writeHead(r.status,Object.fromEntries(r.headers));res.end(Buffer.from(await r.arrayBuffer()));}
 catch{res.writeHead(400,{'Cache-Control':'no-store'});res.end()}
});
const listen=s=>new Promise(resolve=>s.listen(0,'127.0.0.1',()=>resolve('http://127.0.0.1:'+s.address().port)));
front=await listen(frontend);back=await listen(backend);
fullTemp=mkdtempSync(path.join(os.tmpdir(),'ueben-full-player-'));fullDir=path.join(fullTemp,'library');execFileSync(process.execPath,[fileURLToPath(new URL('../../pages-staging/build_protected_library.mjs',import.meta.url)),fullDir,back]);
const env={UEBEN_MEMBER_FRONTEND_ORIGIN:front,UEBEN_MEMBER_API_ORIGIN:back,UEBEN_MEMBER_API_MODE:'synthetic-local',UEBEN_MEMBER_RATE_KEY:randomBytes(32).toString('hex'),UEBEN_MEMBER_TTL_MS:process.env.MEMBER_FIXTURE_TTL_MS||'600000',UEBEN_MEMBER_RATE_LIMIT:'8',CHOIR_ACCESS:'synthetic-member-only',CHOIR_UPLOAD:'synthetic-upload-only',CHOIR_UNWRAP:'synthetic-internal-signing-secret'};
mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./member-api-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',d1Databases:{DB:'browser-member-db'},r2Buckets:{BUCKET:'browser-member-bucket'},bindings:env});
const db=await mf.getD1Database('DB'),bucket=await mf.getR2Bucket('BUCKET');for(const sql of MEMBER_DDL)await db.prepare(sql).run();await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY, name TEXT, created INTEGER, status TEXT, note TEXT, job_key TEXT)').run();
const metadata={format:'Singen3000-1',sha256:id,title:'Original synthetic tone',composer:'Technical fixture',bpm:60,voices:['S'],starts:[0,1],printedBars:[1],music:[[0,1,0,[69]]],marks:[[1,.8],[2,.8]],scores:[['iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf5kAAAAASUVORK5CYII=',[0,1]]]};const raw=Buffer.from(JSON.stringify({format:'UEBEN-SPLIT-1',metadata,audio:[{part:0,bytes:mp3.length,sha256:stemHash}]})),hash=sha(raw);await bucket.put(manifestPath(id,hash),raw);await bucket.put(stemPath(id,hash,0),mp3);await bucket.put('players/'+id,raw,{customMetadata:{storage:'split-v1',packageHash:hash}});await db.prepare("INSERT INTO score_queue VALUES(?,?,0,'Published',NULL,NULL)").bind(id,'original synthetic technical fixture.pdf').run();await db.prepare('INSERT INTO member_api_approved_sources VALUES(?,?,?,1)').bind(id,hash,sha('synthetic only rights fixture')).run();
console.log('MEMBER_FIXTURE_READY:'+JSON.stringify({front,back,stemHash}));
let closing=false;async function close(){if(closing)return;closing=true;frontend.close();backend.close();await mf.dispose();if(fullTemp)rmSync(fullTemp,{recursive:true,force:true});process.exit(0);}process.on('SIGTERM',close);process.on('SIGINT',close);
