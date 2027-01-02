import {hostedPolicy} from './hosted-policy.js'
import {valid} from './queue.js'
import {streamSplitPlayer,manifestPath,readManifest} from './split-storage.js'
const max=22*1024*1024
export function checkMetadata(d){
 const check=(ok,msg)=>{if(!ok)throw Error(msg)}
 const str=(s,n)=>typeof s==='string'&&s.trim().length>0&&s.length<=n&&!/[<>&"\x00-\x1f]/.test(s)
 const array=(a,n)=>Array.isArray(a)&&a.length>0&&a.length<=n
 const range=(x,a,b)=>Number.isFinite(x)&&x>=a&&x<=b
 const increasing=(a,min,max)=>a.every((t,i)=>range(t,min,max)&&(!i||t>a[i-1]))
 check(d&&d.format==='Singen3000-1'&&typeof d.sha256==='string'&&/^[a-f0-9]{64}$/.test(d.sha256),'Choose the Singen3000 JSON file from ChatGPT.')
 check(str(d.title,100)&&str(d.composer,80)&&range(d.bpm,30,200)&&Number.isInteger(d.bpm),'Check the title, composer and BPM.')
 check(array(d.voices,12)&&d.voices.every(x=>str(x,32))&&new Set(d.voices).size===d.voices.length,'Check the part names.')
 check(array(d.starts,1001)&&d.starts.length>1&&d.starts[0]===0&&increasing(d.starts,0,1200),'Check bar times.')
 const end=d.starts.at(-1),count=d.starts.length-1
 if(d.beatTimes!==undefined){
  check(array(d.beatTimes,16000)&&d.beatTimes[0]===0&&d.beatTimes.at(-1)<end&&increasing(d.beatTimes,0,end)&&d.starts.slice(0,-1).every(t=>d.beatTimes.includes(t)),'Check exact performed beat times.')
 }
 check(array(d.printedBars,1000)&&d.printedBars.length===count&&d.printedBars.every(x=>Number.isInteger(x)&&range(x,0,9999)),'Check printed bar numbers.')
 check(array(d.music,50000),'Missing music.')
 const seen=new Set()
 let last=0
 for(const n of d.music){
  check(Array.isArray(n)&&n.length===4,'Check note format.')
  const [s,t,v,p]=n
  check(range(s,last,end)&&range(t,.01,end)&&s+t<=end+.005&&Number.isInteger(v)&&range(v,0,d.voices.length-1)&&array(p,8)&&p.every(x=>Number.isInteger(x)&&range(x,21,108)),'Check note order, pitches and durations.')
  last=s;seen.add(v)
 }
 check(seen.size===d.voices.length,'Missing vocal line.')
 check(array(d.marks,2000)&&d.marks.every(a=>Array.isArray(a)&&a.length===2&&range(a[1],.05,1.3))&&increasing(d.marks.map(x=>x[0]),1,count+1)&&d.marks[0][0]===1&&d.marks.at(-1)[0]===count+1,'Check dynamics.')
 const base=s=>typeof s==='string'&&s.length>80&&s.length%4===0&&!/[^a-zA-Z0-9+/=]/.test(s)
 check(array(d.scores,500),'Missing score images.')
 let bars=0
 for(const row of d.scores){
  check(Array.isArray(row)&&row.length===2&&base(row[0])&&row[0].startsWith('iVBORw0KGgo')&&array(row[1],101)&&row[1].length>=2&&increasing(row[1],0,1),'Check PNG systems and bar positions.')
  bars+=row[1].length-1
 }
 check(bars===count,'Score images and playback bars do not match.')
}
export function checkPiece(d){
 checkMetadata(d)
 const base=s=>typeof s==='string'&&s.length>80&&s.length%4===0&&!/[^a-zA-Z0-9+/=]/.test(s)
 if(!Array.isArray(d.audio)||d.audio.length!==d.voices.length||!d.audio.every(s=>base(s)&&/^(SUQz|\/\/)/.test(s)))throw Error('Include one MP3 for every part.')
}
export async function pieces(req,env,headers){
 const send=(data,status=200)=>Response.json(data,{headers,status})
 const token=(req.headers.get('authorization')||'').replace(/^Bearer /,'')
 const read=req.method==='GET'
 if(!await valid(token,env,read?'listen':'upload'))return send({message:'Please sign in again.'},401)
 const bucket=env.BUCKET,prefix='players/',id=new URL(req.url).searchParams.get('id')
 const stable=hostedPolicy(req,env)!==null
 const slot=async ident=>stable?await env.DB.prepare("SELECT a.package_hash FROM member_visible_slots a JOIN member_visibility_proofs p ON p.proof_sha=a.proof_sha AND p.source=a.source AND p.package_hash=a.package_hash AND p.rights_sha=a.rights_sha WHERE a.source=? AND a.enabled=1").bind(ident).first():env.UEBEN_REVISION_ENABLED==='1'?await env.DB.prepare('SELECT package_hash FROM player_slots WHERE source=?').bind(ident).first():null
 if(read&&id){
  if(!/^[a-f0-9]{64}$/.test(id))return send({},400)
  const obj=await bucket.get(prefix+id)
  if(!obj)return send({},404)
  if(obj.customMetadata?.storage==='split-v1'){
   if(!env.DB||!(await env.DB.prepare("SELECT id FROM score_queue WHERE id=? AND status='Published'").bind(id).first()))return send({},404)
   const selected=await slot(id);
   if(stable&&!selected)return send({},404)
   if(selected)return streamSplitPlayer(await bucket.get(manifestPath(id,selected.package_hash)),bucket,id,headers,selected.package_hash);
   return streamSplitPlayer(obj,bucket,id,headers)
  }
  return new Response(obj.body,{headers:{...headers,'Content-Type':'application/json'}})
 }
 if(read){
  let page,items=[]
  do{
   page=await bucket.list({prefix,include:['customMetadata'],cursor:page?.cursor})
   for(const obj of page.objects){const {storage,packageHash,...display}=obj.customMetadata||{};const ident=obj.key.slice(prefix.length)
    if(storage==='split-v1'&&(!env.DB||!(await env.DB.prepare("SELECT id FROM score_queue WHERE id=? AND status='Published'").bind(ident).first())))continue
    const selected=storage==='split-v1'?await slot(ident):null;
    if(stable&&storage==='split-v1'&&!selected)continue
    if(selected){
     try{const d=await readManifest(await bucket.get(manifestPath(ident,selected.package_hash)),ident,selected.package_hash);checkMetadata(d.metadata);items.push({id:ident,title:d.metadata.title,composer:d.metadata.composer,parts:String(d.metadata.voices.length),seconds:String(Math.round(d.metadata.starts.at(-1))),bpm:String(d.metadata.bpm)});}catch{return send({message:'Player unavailable'},503);}
    }else items.push({id:ident,...display})
   }
  }while(page.truncated)
  return send(items)
 }
 if(stable||req.method!=='POST'||!req.body)return send({},405)
 const reader=req.body.getReader(),chunks=[]
 let size=0
 while(true){
  const {done,value}=await reader.read()
  if(done)break
  size+=value.length
  if(size>max){await reader.cancel();return send({message:'The player exceeds 22 MB.'},413)}
  chunks.push(value)
 }
 const raw=new Uint8Array(size)
 let offset=0
 for(const chunk of chunks){raw.set(chunk,offset);offset+=chunk.length}
 chunks.length=0
 let d
 try{d=JSON.parse(new TextDecoder().decode(raw));checkPiece(d)}
 catch{return send({message:'Invalid player data. Ask ChatGPT to verify the file.'},400)}
 if(await env.DB.prepare("SELECT id FROM score_queue WHERE id=? AND status IN ('Queued','Publishing','Needs review','Published','Already in library')").bind(d.sha256).first())return send({message:'This PDF is already queued or published.'},409)
 const meta={title:d.title,composer:d.composer,parts:String(d.voices.length),seconds:String(Math.round(d.starts.at(-1))),bpm:String(d.bpm)}
 const result=await bucket.put(prefix+d.sha256,raw,{onlyIf:{etagDoesNotMatch:'*'},customMetadata:meta})
 if(!result)return send({message:'This score is already in the library.'},409)
 return send({ok:true},201)
}

