// Immutable private multipart layout. The existing member player still reads
// Singen3000-1 JSON. Stream base64 per part, without assembling a huge JSON blob.
export const HEX=/^[a-f0-9]{64}$/;
export const MANIFEST_MAX=22*1024*1024;
export const STEM_MAX=20*1024*1024;
export const TOTAL_MAX=160*1024*1024;
export const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('');
export const sha=async raw=>hex(await crypto.subtle.digest('SHA-256',raw));
export const stemPath=(id,hash,i)=>'render-staging/'+id+'/'+hash+'/audio/'+i;
export const manifestPath=(id,hash)=>'render-staging/'+id+'/'+hash+'/manifest.json';

export function checkDescriptors(d){
 if(!d||Object.keys(d).sort().join(',')!=='audio,format,metadata'||d.format!=='UEBEN-SPLIT-1'||!d.metadata||Object.hasOwn(d.metadata,'audio')||!HEX.test(d.metadata.sha256)||!Array.isArray(d.metadata.voices)||!Array.isArray(d.audio)||d.audio.length!==d.metadata.voices.length||d.audio.length<1||d.audio.length>12)throw Error('Invalid split manifest');
 let total=0;for(let i=0;i<d.audio.length;i++){
  const a=d.audio[i];if(!a||Object.keys(a).sort().join(',')!=='bytes,part,sha256'||a.part!==i||!Number.isInteger(a.bytes)||a.bytes<64||a.bytes>STEM_MAX||!HEX.test(a.sha256))throw Error('Invalid stem descriptor');total+=a.bytes;
 }
 if(total>TOTAL_MAX)throw Error('Audio exceeds total budget');
}
export async function readExact(obj,limit){
 if(!obj||obj.size>limit)throw Error('Missing or oversized object');
 const raw=new Uint8Array(await obj.arrayBuffer());if(raw.length!==obj.size)throw Error('Object length mismatch');return raw;
}
export async function readManifest(obj,id,hash){
 if(!HEX.test(id)||!HEX.test(hash))throw Error('Invalid path');
 const raw=await readExact(obj,MANIFEST_MAX);if(await sha(raw)!==hash)throw Error('Manifest hash mismatch');
 const d=JSON.parse(new TextDecoder('utf-8',{fatal:true}).decode(raw));checkDescriptors(d);
 if(d.metadata.sha256!==id)throw Error('Manifest identity mismatch');
 return d;
}
const enc=new TextEncoder();
async function* playerChunks(d,bucket,id,hash){
 yield enc.encode(JSON.stringify(d.metadata).slice(0,-1)+',"audio":[');
 for(let i=0;i<d.audio.length;i++){
  const desc=d.audio[i],obj=await bucket.get(stemPath(id,hash,i)),raw=await readExact(obj,STEM_MAX);
  if(raw.length!==desc.bytes||await sha(raw)!==desc.sha256)throw Error('Audio integrity mismatch');
  yield enc.encode(i?', "':'"');
  // Chunk length divisible by three, so base64 padding only ends each part.
  for(let n=0;n<raw.length;n+=24576)yield enc.encode(btoa(String.fromCharCode(...raw.subarray(n,n+24576))));
  yield enc.encode('"');
 }
 yield enc.encode(']}');
}
export async function streamSplitPlayer(obj,bucket,id,headers,explicitHash=null){
 try{
  const hash=explicitHash||obj.customMetadata?.packageHash,d=await readManifest(obj,id,hash);
  // A missing object must not produce an apparently complete player response.
  for(let i=0;i<d.audio.length;i++){const part=await bucket.head(stemPath(id,hash,i));if(!part||part.size!==d.audio[i].bytes)throw Error('Missing audio');}
  const iterator=playerChunks(d,bucket,id,hash);
  const stream=new ReadableStream({async pull(controller){try{const next=await iterator.next();if(next.done)controller.close();else controller.enqueue(next.value);}catch(e){controller.error(e);}},cancel(){return iterator.return();}});
  return new Response(stream,{headers:{...headers,'Content-Type':'application/json'}});
 }catch{return Response.json({message:'Player unavailable'},{headers,status:503});}
}
