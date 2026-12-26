const enc=new TextEncoder()
const hex=bytes=>Array.from(new Uint8Array(bytes),b=>b.toString(16).padStart(2,'0')).join('')
async function signing(env){
 return crypto.subtle.importKey('raw',enc.encode(env.CHOIR_UNWRAP),{name:'HMAC',hash:'SHA-256'},false,['sign','verify'])
}
export async function ticket(env,scope='upload'){
 const expiry=Date.now()+12*3600000
 return expiry+'.'+hex(await crypto.subtle.sign('HMAC',await signing(env),enc.encode(scope+':'+expiry)))
}
export async function valid(token,env,scope='upload'){
 if(!/^\d{13}\.\w{64}$/.test(token)||(scope==="upload"&&!env.CHOIR_UPLOAD)||!env.CHOIR_UNWRAP)return false
 const [expiry,tag]=token.split('.')
 return Number(expiry)>Date.now()&&crypto.subtle.verify('HMAC',await signing(env),Uint8Array.from(tag.match(/../g),s=>parseInt(s,16)),enc.encode(scope+':'+expiry))
}
export async function queue(req,env,headers){
 const db=env.DB,bucket=env.BUCKET
 const path=new URL(req.url).pathname
 const send=(data,status=200)=>Response.json(data,{headers,status})
 const error=(message,status=400)=>send({message},status)
 const token=(req.headers.get('authorization')||'').replace(/^Bearer /,'')
 if(path==='/score-job'&&req.method==='POST'){
  if(!/^[a-f0-9]{64}$/.test(token))return error('Unauthorized',401)
  const job=await db.prepare("SELECT id FROM score_queue WHERE job_key=? AND status='Queued'").bind(token).first()
  if(!job)return error('Unavailable',404)
  const action=req.headers.get('x-action')
  if(action==='read'){
   const pdf=await bucket.get('scores/'+job.id)
   if(!pdf)return error('Missing file',404)
   return new Response(pdf.body,{headers:{...headers,'Content-Type':'application/pdf','Content-Disposition':'attachment; filename="score.pdf"'}})
  }
  if(!['Published','Needs review','Already in library'].includes(action))return error('Unknown action')
  const note=String((await req.json()).note||'').slice(0,240)
  const result=await db.prepare("UPDATE score_queue SET status=?, note=?, job_key=NULL WHERE job_key=? AND status='Queued'").bind(action,note,token).run()
  return result.meta.changes===1?send({ok:true}):error('Queue state changed',409)
 }
 if(!await valid(token,env))return error('Please sign in again with the upload password.',401)
 if(!db||!bucket)return error('Storage unavailable',503)
 if(req.method==='GET'){
  const result=await db.prepare('SELECT name,created,status,note FROM score_queue ORDER BY created DESC LIMIT 100').all()
  return send(result.results)
 }
 if(req.method!=='POST'||path!=='/scores')return error('Unsupported request',405)
 const max=20*1024*1024
 const length=Number(req.headers.get('content-length'))
 if(!req.body||length>max)return error('Choose a PDF up to 20 MB.',413)
 let name
 try{name=decodeURIComponent(req.headers.get('x-name')||'').trim()}catch{}
 if(!name||name.length>200||!/^.+\.pdf$/i.test(name)||/[\\/\x00-\x1f]/.test(name)||req.headers.get('content-type')!=='application/pdf')return error('Choose a PDF score with a valid filename.')
 const chunks=[]
 let size=0
 const reader=req.body.getReader()
 while(true){
  const {done,value}=await reader.read()
  if(done)break
  size+=value.length
  if(size>max){await reader.cancel();return error('Choose a PDF up to 20 MB.',413)}
  chunks.push(value)
 }
 const data=new Uint8Array(size)
 let offset=0
 for(const chunk of chunks){data.set(chunk,offset);offset+=chunk.length}
 chunks.length=0
 const str=b=>new TextDecoder().decode(b)
 if(!str(data.slice(0,8)).startsWith('%PDF-')||!str(data.slice(-2048)).includes('%%EOF'))return error('This PDF looks incomplete. Please export it again.')
 const id=hex(await crypto.subtle.digest('SHA-256',data))
 if(await bucket.head('players/'+id))return error('This score is already published.',409)
 if(await db.prepare('SELECT id FROM score_queue WHERE id=?').bind(id).first())return error('This PDF was already added.',409)
 await bucket.put('scores/'+id,data,{httpMetadata:{contentType:'application/pdf'}})
 const insert=await db.prepare("INSERT OR IGNORE INTO score_queue (id,name,created,status,job_key) VALUES (?,?,?,'Queued',?)").bind(id,name,Date.now(),hex(crypto.getRandomValues(new Uint8Array(32)))).run()
 return insert.meta.changes?send({ok:true},201):error('This PDF was already added.',409)
}
