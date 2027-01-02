/** Local-only two-origin HTTP harness for actual browser CORS/security tests. */
import http from 'node:http';import fs from 'node:fs';import path from 'node:path';import {fileURLToPath} from 'node:url';
import {createSyntheticPracticeApi} from './protected_mock_api.mjs';
const here=path.dirname(fileURLToPath(import.meta.url));let front,back,handler;
const frontend=http.createServer((req,res)=>{
 if(req.method!=='GET'){res.writeHead(405);res.end();return;}
 if(req.url==='/singen3000/practiceroom/library/client.mjs'){res.writeHead(200,{'Content-Type':'text/javascript','Cache-Control':'no-store'});res.end(fs.readFileSync(path.join(here,'protected_client.mjs')));return;}
 if(req.url!=='/singen3000/practiceroom/library/'){res.writeHead(404);res.end();return;}
 const html=`<!doctype html><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>Original synthetic protected frontend fixture</title><link rel="icon" href="data:,"><h1>Test-only library</h1><form><label>Fixture password <input type="password" required id="password"></label><button>Unlock</button></form><button id="show" type="button">Show password</button><button id="lock" type="button">Logout</button><button id="upload" type="button">Upload queue</button><p id="status" role="status">Locked</p><pre id="catalogue"></pre><script type="module">
 import{PracticeApi}from './client.mjs';const api=new PracticeApi({origin:${JSON.stringify(back)},localTest:true});const $=id=>document.getElementById(id);document.querySelector('form').onsubmit=async e=>{e.preventDefault();$('catalogue').textContent='';try{const p=$('password').value;$('password').value='';$('password').type='password';await api.unlock(p);$('catalogue').textContent=JSON.stringify(await api.catalogue());$('status').textContent='Unlocked'}catch(e){console.warn('Synthetic login diagnostic:',e.name,e.message);$('status').textContent='Denied'}};$('show').onclick=()=>{$('password').type=$('password').type==='password'?'text':'password'};$('upload').onclick=async()=>{try{await api.uploadQueue();$('status').textContent='Upload allowed'}catch{$('status').textContent='Upload denied'}};$('lock').onclick=async()=>{try{await api.logout()}finally{$('catalogue').textContent='';$('status').textContent='Locked'}};
 </script>`;
 res.writeHead(200,{'Content-Type':'text/html','Cache-Control':'no-store','Content-Security-Policy':`default-src 'none'; script-src 'self' 'unsafe-inline'; connect-src ${back}; img-src data:; form-action 'none'; base-uri 'none'`});res.end(html);
});
const backend=http.createServer(async(req,res)=>{
 try{
  const method=req.method;let body=undefined;if(method==='POST'){let chunks=[],size=0;for await(const c of req){size+=c.length;if(size>2048)throw Error('Oversize local fixture');chunks.push(c)}body=Buffer.concat(chunks)}
  const request=new Request(back+req.url,{method,headers:req.headers,body});const r=await handler(request,{trustedClientId:'local-browser-fixture'});res.writeHead(r.status,Object.fromEntries(r.headers));res.end(Buffer.from(await r.arrayBuffer()));
 }catch{res.writeHead(400,{'Cache-Control':'no-store'});res.end()}
});
const listen=s=>new Promise(resolve=>s.listen(0,'127.0.0.1',()=>resolve('http://127.0.0.1:'+s.address().port)));
front=await listen(frontend);back=await listen(backend);handler=createSyntheticPracticeApi({syntheticOnly:true,frontendOrigin:front,backendOrigin:back,authenticate:async p=>p==='fixture-member'?'listen':p==='fixture-admin'?'admin':null,allowAttempt:async()=>true,catalogue:async()=>({pieces:[{id:'original-placeholder',title:'Original fixture'}]}),piece:async()=>({synthetic:true}),uploadQueue:async()=>({syntheticOnly:true,records:[]})});
console.log(JSON.stringify({front,back}));
