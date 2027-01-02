/** Exact validated presentation only; no fetch, credentials, or deployment. */
import {checkPiece} from './protected_validator.mjs';
const hash=/^[a-f0-9]{64}$/;
const clean=(v,n)=>typeof v==='string'&&v.trim().length>0&&v.length<=n&&!/[<>&"\x00-\x1f]/.test(v);
const keys=(value,expected)=>value&&typeof value==='object'&&!Array.isArray(value)&&Object.keys(value).sort().join(',')===expected.slice().sort().join(',');
const require=(condition)=>{if(!condition)throw Error('Invalid protected player data')};
export function catalogueEntries(response){
 require(keys(response,['pieces'])&&Array.isArray(response.pieces)&&response.pieces.length<=1000);
 const seen=new Set();
 return response.pieces.map(p=>{
  require(keys(p,['id','title','composer','parts','bpm'])&&hash.test(p.id)&&!seen.has(p.id)&&clean(p.title,100)&&clean(p.composer,80)&&Number.isInteger(p.parts)&&p.parts>=1&&p.parts<=12&&Number.isInteger(p.bpm)&&p.bpm>=30&&p.bpm<=200);
  seen.add(p.id);return {...p};
 }).sort((a,b)=>a.title.localeCompare(b.title)||a.id.localeCompare(b.id));
}
export function playerDocument(template,summary,d){
 require(keys(summary,['id','title','composer','parts','bpm'])&&hash.test(summary.id));
 checkPiece(d);
 require(d.sha256===summary.id&&d.title===summary.title&&d.composer===summary.composer&&d.voices.length===summary.parts&&d.bpm===summary.bpm);
 // Enforce the split-package audio and metadata bounds again client-side.
 // Nothing from the source can become markup or executable text.
 let audio=0,images=0;
 for(const x of d.audio){require(x.length<=Math.ceil(20*1024*1024/3)*4);audio+=x.length;}
 for(const [x] of d.scores)images+=x.length;
 require(audio<=Math.ceil(160*1024*1024/3)*4+48&&images<=22*1024*1024);
 const encode=x=>JSON.stringify(x).replaceAll('<','\\u003c').replaceAll('>','\\u003e').replaceAll('&','\\u0026').replaceAll('\u2028','\\u2028').replaceAll('\u2029','\\u2029');
 const escape=x=>String(x).replaceAll('&','&amp;').replaceAll('<','&lt;').replaceAll('>','&gt;').replaceAll('"','&quot;').replaceAll("'",'&#39;');
 const count=d.starts.length-1,fields={title:escape(d.title),composer:escape(d.composer),parts:d.voices.length,bpm:d.bpm,count,initial:Math.min(count,5),voices:encode(d.voices),music:encode(d.music),starts:encode(d.starts),printedBars:encode(d.printedBars),beatTimes:encode(d.beatTimes??null),marks:encode(d.marks),audio:encode(d.audio.map(s=>'data:audio/mpeg;base64,'+s)),scores:encode(d.scores.map(([img,x])=>[img,x.map(v=>49+493*v)]))};
 return template.replace(/@@(\w+)@@/g,(_,name)=>{require(Object.hasOwn(fields,name));return fields[name]});
}
