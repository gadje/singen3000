/** Read-only inventory of an authorized local legacy Site source checkout.
 * Never executes HTML/JavaScript, reconstructs notation, makes network calls,
 * returns note/audio bytes, or grants publication rights.
 * Run with a trusted installed JavaScript parser from the existing project.
 */
import fs from 'node:fs';import path from 'node:path';import {createHash} from 'node:crypto';import {createRequire} from 'node:module';
const [rootArg,outputArg,configArg]=process.argv.slice(2);
if(!rootArg||!outputArg||!configArg||fs.existsSync(outputArg))throw Error('Usage: legacy_static_inventory.mjs AUTHORIZED_SITE_CHECKOUT NEW_PRIVATE_REPORT PRIVATE_ROUTE_CONFIG');
const config=JSON.parse(fs.readFileSync(configArg,'utf8'));if(!config||typeof config.aliases!=='object'||!Array.isArray(config.customRoutes))throw Error('Explicit existing route aliases and custom routes required');
const root=fs.realpathSync(rootArg),music=path.join(root,'music'),require=createRequire(path.join(root,'package.json')),parse=require('@babel/parser').parse;
const hash=x=>createHash('sha256').update(x).digest('hex');
function exactFile(p){const v=fs.realpathSync(p);if(!v.startsWith(music+path.sep)||!fs.statSync(v).isFile())throw Error('Asset outside authorized music directory');return v}
function literal(n){
 if(!n)throw Error('Missing literal');
 if(['StringLiteral','NumericLiteral','BooleanLiteral'].includes(n.type))return n.value;
 if(n.type==='NullLiteral')return null;
 if(n.type==='ArrayExpression')return n.elements.map(literal);
 if(n.type==='UnaryExpression'&&n.operator==='-'&&n.argument.type==='NumericLiteral')return -n.argument.value;
 throw Error('Not a static literal');
}
function decls(html){const values=new Map(),statements=[];for(const m of html.matchAll(/<script(?:[^>]*)>([\s\S]*?)<\/script>/g)){const a=parse(m[1],{sourceType:'unambiguous'});for(const n of a.program.body){statements.push(n);if(n.type==='VariableDeclaration')for(const v of n.declarations)if(v.id.type==='Identifier'&&v.init&&!values.has(v.id.name))values.set(v.id.name,v.init)}}return {values,statements}}
const clean=x=>x.replace(/<[^>]*>/g,'').trim();
const catalogue=fs.readFileSync(exactFile(path.join(music,'library.html')),'utf8');
const entries=[];
for(const m of catalogue.matchAll(/<article>([\s\S]*?)<\/article>/g)){
 const row=m[1],title=/<h2>([\s\S]*?)<\/h2>/.exec(row),composer=/<p>([\s\S]*?)<\/p>/.exec(row),href=/href="([^"]+)"/.exec(row);
 if(!title||!composer||!href)throw Error('Malformed existing catalogue entry');
 const route=href[1].replace(/^\//,'').replace(/\.html$/,'');if(!/^[a-z0-9-]+$/.test(route))throw Error('Unexpected nonlocal player route');
 const fname=Object.hasOwn(config.aliases,route)?config.aliases[route]:route+'.html';if(typeof fname!=='string'||!/^[a-z0-9-]+\.html$/.test(fname))throw Error('Invalid configured local alias');const f=exactFile(path.join(music,fname)),raw=fs.readFileSync(f),html=raw.toString('utf8');
 const info={title:clean(title[1]),composer:clean(composer[1]),legacy_route:'/'+route,player_path:'music/'+fname,player_html_sha256:hash(raw),publication_authorized:false};
 if(config.customRoutes.includes(route)){entries.push({...info,kind:'custom_existing_track_player',action:'preserve_exact_existing_protected_route'});continue}
 try{
 const {values,statements}=decls(html),get=k=>literal(values.get(k)),voices=get('voices'),notes=get('music'),scores=get('scores'),marks=get('marks'),files=get('robotFiles');
 if(!Array.isArray(voices)||!Array.isArray(notes)||!Array.isArray(scores)||!Array.isArray(marks)||!Array.isArray(files)||files.length!==voices.length||voices.some(x=>typeof x!=='string'))throw Error('Invalid shape');
 const bars=scores.reduce((n,x)=>{if(!Array.isArray(x)||!Array.isArray(x[1]))throw Error('Invalid score map');return n+x[1].length-1},0);
 const bpmMatch=/<input[^>]*id="speed"[^>]*value="(\d+)"/.exec(html);if(!bpmMatch)throw Error('Missing exact existing BPM');
 const bpm=Number(bpmMatch[1]);let starts=null,barMap='missing';
 if(values.has('starts')){starts=get('starts');barMap='explicit_existing_starts'}
 else{
  // Recognize only the exact existing fixed-bar arithmetic, not arbitrary score generation.
  const sec=values.get('secs');if(sec?.type==='ArrayExpression'&&sec.elements.length===1&&literal(sec.elements[0])===0){
   const f=statements.find(n=>n.type==='ForStatement'&&n.body?.type==='BlockStatement'&&n.body.body?.length===1&&n.body.body[0].expression?.callee?.object?.name==='secs'&&n.body.body[0].expression?.callee?.property?.name==='push');
   const a=f?.body?.body?.[0]?.expression?.arguments?.[0];
   if(f?.init?.declarations?.[0]?.id?.name==='b'&&literal(f.init.declarations[0].init)===1&&f.test?.operator==='<='&&f.test.left?.name==='b'&&f.test.right?.name==='count'&&f.update?.operator==='++'&&f.update.argument?.name==='b'){
    const mult=n=>n?.type==='BinaryExpression'&&n.operator==='*'&&n.left?.name==='b'&&n.right?.type==='NumericLiteral'?n.right.value:null;
    let factor=mult(a);if(a?.type==='BinaryExpression'&&a.operator==='/'&&a.right?.type==='NumericLiteral'){let x=mult(a.left);if(x!==null)factor=x/a.right.value}
    if(Number.isFinite(factor)&&factor>0){starts=Array.from({length:bars+1},(_,b)=>{if(a.operator==='/')return b*mult(a.left)/a.right.value;return b*factor});barMap='exact_existing_fixed_bar_formula'}
   }
  }
 }
 if(!starts||starts.length!==bars+1||starts[0]!==0||starts.some((x,i)=>!Number.isFinite(x)||i>0&&x<=starts[i-1]))throw Error('Existing bar timing not independently representable');
 const printed=values.has('printedBars')?get('printedBars'):null;
 if(printed&&printed.length!==bars)throw Error('Existing printed-bar map incomplete');
 const grids=values.has('beatGrid')?get('beatGrid'):null;
 const tracks=files.map((file,i)=>{if(typeof file!=='string'||!file.endsWith('.mp3')||file.includes('..')||path.isAbsolute(file)||file.includes(':'))throw Error('Unexpected local stem path');const real=exactFile(path.join(music,file));const b=fs.readFileSync(real);return {part:i,voice:voices[i],path:'music/'+path.relative(music,real),bytes:b.length,sha256:hash(b)}});
 entries.push({...info,kind:'existing_satb_player',voices:voices.length,notes:notes.length,score_systems:scores.length,bars,bpm,bar_timing:barMap,printed_bar_map:printed?'explicit':'legacy sequential display only',beat_grid:grids?'explicit existing':'legacy metronome formula or default',notes_sha256:hash(JSON.stringify(notes)),bar_timing_sha256:hash(JSON.stringify(starts)),marks_sha256:hash(JSON.stringify(marks)),score_system_sha256:hash(JSON.stringify(scores)),tracks,action:'requires exact source permission plus release evidence reconciliation'});
 }catch{entries.push({...info,kind:'existing_player_held',action:'preserve legacy protected route; no inference of missing format'});}
}
const report={format:'ueben-legacy-static-inventory-1',catalogue_sha256:hash(catalogue),count:entries.length,publication_authorized:false,entries};
fs.writeFileSync(outputArg,JSON.stringify(report,null,2)+'\n',{mode:0o600,flag:'wx'});
console.log(JSON.stringify({count:entries.length,regular:entries.filter(x=>x.kind==='existing_satb_player').length,held:entries.filter(x=>x.kind==='existing_player_held').length,custom:entries.filter(x=>x.kind==='custom_existing_track_player').length,publication_authorized:false}));
