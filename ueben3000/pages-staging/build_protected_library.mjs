/** Test-only static protected player; no actual backend origin or deployment. */
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url)),source=path.resolve(here,'../site-source');
const [outputArg,originArg,...rest]=process.argv.slice(2);
const hosted=rest.length===2&&rest[0]==='--hosted',frontend=hosted?new URL(rest[1]):null;
if((rest.length&&!hosted)||!outputArg||!originArg)throw Error('Usage: build_protected_library.mjs NEW_DIR API_ORIGIN [--hosted FRONTEND_ORIGIN]');
const output=path.resolve(outputArg),u=new URL(originArg);
const exactHttps=(url,raw)=>url.protocol==='https:'&&url.origin===raw&&url.pathname==='/'&&!url.search&&!url.hash&&!url.username&&!url.password&&!/(^|\.)(localhost|invalid|test|example)$/.test(url.hostname)&&!['example.com','example.net','example.org'].some(x=>url.hostname===x||url.hostname.endsWith('.'+x));
const loopback=u.protocol==='http:'&&['127.0.0.1','localhost'].includes(u.hostname)&&u.port&&!u.username&&!u.password&&u.pathname==='/'&&!u.search&&!u.hash;
if(fs.existsSync(output)||(!hosted&&!loopback)||(hosted&&(!exactHttps(u,originArg)||!exactHttps(frontend,rest[1])||u.origin===frontend.origin)))throw Error('New disposable directory and exact selected origins required');
const read=name=>fs.readFileSync(path.join(source,name),'utf8');
process.chdir(source);
const {addSinging}=await import(pathToFileURL(path.join(source,'sing-build.mjs')).href);
const {themed}=await import(pathToFileURL(path.join(source,'theme.mjs')).href);
let template=themed(addSinging(read('member-base.html')),'member.html');
const replace=(a,b)=>{if(!template.includes(a))throw Error('Missing generic anchor '+a);template=template.replace(a,()=>b)};
replace('<meta charset=utf-8>','<meta charset=utf-8><meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src \'none\'; script-src \'unsafe-inline\'; style-src \'unsafe-inline\'; img-src data:; connect-src data:; media-src data: blob:; frame-src \'none\'; form-action \'none\'; base-uri \'none\'">');
replace('<a id="library" href="/library">Music Library</a>','<span id="library" hidden></span>');
replace("$('save').onclick=offlineSave\n$('saveMobile').onclick=()=>$('save').click()", "$('save').remove();$('saveMobile').remove()");
const offlineStart=template.indexOf('async function offlineSave(){'),offlineEnd=template.indexOf("$('save').remove()",offlineStart);
if(offlineStart<0||offlineEnd<offlineStart)throw Error('Offline export anchor differs');
template=template.slice(0,offlineStart)+template.slice(offlineEnd);
replace("const code=document.currentScript.textContent,original='<!doctype html>'+document.documentElement.outerHTML.split('<script>')[0];",'');
replace("mix();icon();loopStyle();draw(0);tick()",`mix();icon();loopStyle();draw(0);tick();
window.disposeProtectedPlayer=()=>{
 ++attempt;++robotRevision;
 try{pauseAudio();coach.release()}catch{}
 try{if(ctx){ctx.onstatechange=null;ctx.close().catch(()=>{});ctx=null}}catch{}
 rawRobot=[];robotJobs=[];rendered=[];robotFiles.length=0;music.length=0;scores.length=0;cache.clear();
};
window.addEventListener('pagehide',window.disposeProtectedPlayer,{once:true});
if(parent!==window)parent.postMessage({type:'ueben-player-loaded'},location.origin);`);
const required=new Set(['title','composer','parts','bpm','count','initial','voices','music','starts','printedBars','beatTimes','marks','audio','scores']);
for(const match of template.matchAll(/@@(\w+)@@/g))required.delete(match[1]);
if(required.size||template.length>150000||!template.includes('const samples={}')||/\/sealed\/|singen-access-v1|LOGO_DATA|data:audio\/mpeg;base64,[A-Za-z0-9+/]{40}/.test(template))throw Error('Non-generic template or missing placeholders');
// Same backend validation source, without storage/queue imports or handlers.
const validator=fs.readFileSync(path.join(here,'../site-integration/worker/pieces.js'),'utf8'),start=validator.indexOf('export function checkMetadata'),end=validator.indexOf('export async function pieces');
if(start<0||end<=start)throw Error('Missing shared validator');
const css=`*{box-sizing:border-box}[hidden]{display:none!important}body{margin:0;background:#f6eff6;color:#24244e;font:16px/1.5 system-ui,sans-serif}main{max-width:900px;margin:32px auto;padding:0 16px}h1{font:2.5rem Georgia,serif}a{color:inherit}button,input{font:inherit;border:1px solid #9393a8;border-radius:10px;padding:12px;background:white;color:inherit}button{cursor:pointer}button:disabled{opacity:.6;cursor:wait}.box{background:white;border-radius:20px;padding:24px;margin-top:16px}.pw{display:flex;gap:8px}.pw input{min-width:0;flex:1}.row{display:flex;justify-content:space-between;align-items:center;gap:8px;flex-wrap:wrap}.piece{display:grid;text-align:left;width:100%;margin:8px 0}.piece span{font-size:.9rem;opacity:.8}#search{width:100%}iframe{width:100%;height:100%;min-height:0;flex:1;border:0;background:white}#player{position:fixed;inset:0;z-index:10;display:flex;flex-direction:column;margin:0;padding:8px;gap:8px;background:#f6eff6}#player-frame{flex:1;min-height:0;display:flex}#player .row{flex:none}#pdf{max-width:100%}@media(prefers-color-scheme:dark){body{background:#24243e;color:#f2eaf5}.box,button,input{background:#36364c;color:#f2eaf5;border-color:#7d7a93}#player{background:#24243e}}`;
const html=`<!doctype html><html lang="en" data-api-origin="${u.origin}" ${hosted?'data-frontend-origin="'+frontend.origin+'"':'data-local-fixture="1"'}><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><meta name="robots" content="noindex"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self'; style-src 'unsafe-inline'; connect-src ${u.origin}; img-src data:; frame-src 'self'; form-action 'none'; base-uri 'none'"><link rel="icon" href="data:,"><title>Üben3000 · ${hosted?'Music Library':'Private library fixture'}</title><style>${css}</style></head><body><main><a href="../">← Üben3000</a><h1>Music Library</h1><p>${hosted?'Enter the choir password to unlock your rehearsal recordings.':'Local technical fixture only. Do not enter your real choir password.'}</p><form class="box" id="login" ${hosted?'hidden':''}><label for="password">${hosted?'Choir password':'Fixture password'}</label><div class="pw"><input required maxlength="128" id="password" type="password" autocomplete="off"><button type="button" id="show">Show</button></div><p><button id="unlock">Unlock</button></p></form><p id="status" role="status">Locked</p><section id="members" hidden><div class="row"><button id="logout" type="button">Lock library</button></div>${hosted?'<div class="box"><h2>Existing rehearsal recordings</h2><p>The original recordings remain available while their verified versions are migrated.</p><a id="legacy-library" href="'+u.origin+'/library" target="_blank" rel="noopener noreferrer">Open existing protected library</a></div>':''}<div class="box" id="grid"><label for="search">Find a piece</label><input id="search" type="search"><p id="empty" hidden></p><div id="list"></div></div><section id="player" hidden><div class="row"><button type="button" id="back">← Music Library</button><button type="button" id="player-logout">Lock library</button></div><div id="player-frame"></div></section><section id="uploads" class="box" hidden><h2>Upload score</h2><form id="upload-form"><label for="pdf">PDF score</label><input required id="pdf" type="file" accept="application/pdf,.pdf"><button id="upload">Submit PDF</button></form><p id="queue-status" role="status"></p></section></section></main><script type="module" src="./protected_library.mjs"></script></body></html>`;
const frame=`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'self' 'unsafe-inline'; style-src 'unsafe-inline'; img-src data:; connect-src data:; media-src data: blob:; frame-src 'none'; form-action 'none'; base-uri 'none'"><title>Rehearsal player</title></head><body>Preparing rehearsal player…<script src="./protected_player_frame.mjs" type="module"></script></body></html>`;
fs.mkdirSync(output);
for(const name of ['protected_client.mjs','protected_library.mjs','protected_player_data.mjs','protected_player_frame.mjs'])fs.copyFileSync(path.join(here,name),path.join(output,name));
for(const [name,value] of Object.entries({'index.html':html,'player-frame.html':frame,'protected_validator.mjs':validator.slice(start,end),'protected_template.mjs':'export const playerTemplate='+JSON.stringify(template)+';\n'}))fs.writeFileSync(path.join(output,name),value);
console.log(hosted?'Static HTTPS candidate built locally. No domain or deployment change.':'Isolated local static protected library built. No deployment.');
