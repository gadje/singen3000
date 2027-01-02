/** Static, original exercise UI preview only; no Pages deployment or private assets. */
import fs from 'node:fs';
import path from 'node:path';
import {fileURLToPath,pathToFileURL} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url));
const source=path.resolve(here,'../site-source');
if(process.argv.length!==3)throw Error('Usage: node build_preview.mjs EMPTY_PREVIEW_DIRECTORY');
const output=path.resolve(process.argv[2]);
// Never replace the actual Pages tree, and never write over an existing directory.
if(fs.existsSync(output)||output===here||output===source||output===path.dirname(source))throw Error('Specify a new disposable output directory');
const read=name=>fs.readFileSync(path.join(source,name),'utf8');
process.chdir(source);const {themed}=await import(pathToFileURL(path.join(source,'theme.mjs')).href);
const csp=`<meta http-equiv="Content-Security-Policy" content="default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; img-src 'self' data:; connect-src 'none'; media-src blob:; base-uri 'none'; form-action 'none'; frame-src 'none'">`;
const label='<div role="note" style="font-size:.85em;margin:10px 0;color:inherit">Local preview · generic practice exercises · protected library not connected</div>';
const header=html=>{for(const name of ['library','harmony','rhythm','melody'])html=html.replaceAll(`href="/${name}"`,`href="./${name}/"`);return html.replace('<head>','<head>'+csp+'<link rel="icon" href="data:,">');};
const image=/\<img alt="" src="data:image\/webp;base64,LOGO_DATA"\>/g;
function exercise(file){
  let html=read(file);
  let engine;
  if(file==='long-tones.html')engine=['sing-engine.js','tones.js','tones-ui.js'].map(read).join('\n');
  else engine=[read('metronome.js').split('const woodCache')[0],read('rhythm.js'),...(file==='melody.html'?['tones.js','sing-engine.js','melody.js','melody-mode.js'].map(read):[]),read('rhythm-ui.js')].join('\n');
  if(!html.includes('/*ENGINE*/')||!html.includes('LOGO_DATA'))throw Error('Existing exercise anchor differs');
  html=html.replace('/*ENGINE*/',()=>engine).replace(image,'').replace('</style>',()=>read('exercise-mobile.css')+'\n</style>');
  html=themed(html,file).replaceAll('href="/"','href="../"').replace('<body><main>','<body><main>'+label);
  return header(html);
}
function home(){
  let html=read('home.html');
  html=html.replace(',url(singen.webp) center 40%/cover','').replace('<img alt="" src="singen.webp">','');
  html=themed(html,'home.html');
  html=html.replace('<b id="mode">Choir access</b>','<b id="mode">Local preview</b>').replace('<button id="switch">Switch password</button>','');
  html=html.replace(/<script>\s*\(\(\)=>\{\s*const slot='singen-access-v1'[\s\S]*?<\/script>/,'');
  if(html.includes('singen-access-v1'))throw Error('Private session code unexpectedly retained');
  for(const name of ['library','harmony','rhythm','melody'])html=html.replaceAll(`href="/${name}"`,`href="./${name}/"`);
  return header(html.replace('<body><main>','<body><main>'+label));
}
function library(){return `<!doctype html><html lang="en"><head><meta charset="utf-8">${csp}<meta name="viewport" content="width=device-width, initial-scale=1"><title>Üben3000 · Library preview</title><style>body{margin:0;background:#f6eff6;color:#24244e;font:16px/1.5 system-ui,sans-serif}main{width:min(720px,92%);margin:32px auto}a{color:#393458}.box{background:#fff;border-radius:20px;padding:24px;margin-top:24px}h1{font-family:Georgia,serif}</style></head><body><main><a href="../">← Üben3000</a><div class="box"><h1>Music Library</h1><p>The private library, login and upload backend are not connected in this local preview.</p><p>No password or personal data is requested or stored. Existing member access remains unchanged until the protected backend and deployment have been reviewed.</p></div></main></body></html>`;}
fs.mkdirSync(output,{recursive:false});
const pages={'index.html':home(),'harmony/index.html':exercise('long-tones.html'),'rhythm/index.html':exercise('rhythm.html'),'melody/index.html':exercise('melody.html'),'library/index.html':library()};
for(const [file,html] of Object.entries(pages)){
  if(/LOGO_DATA|\/sealed\/|\/pieces\?|\/unlock|\/render-publish|singen-access-v1|singen\.webp/.test(html))throw Error('Unexpected protected asset/session reference '+file);
  if(/(?:src|href)=["']\//.test(html))throw Error('Root-relative URL in '+file);
  const dest=path.join(output,file);fs.mkdirSync(path.dirname(dest),{recursive:true});fs.writeFileSync(dest,html);
}
console.log('Code-only local practice-room preview: '+Object.keys(pages).length+' pages. No deployment.');
