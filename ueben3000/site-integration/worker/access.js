import {hostedPolicy} from './hosted-policy.js'
import {admitMemberUpload} from './member-upload.js'
import {hostedRoutes} from './hosted-routes.js'
import {historyBootstrap} from './history-bootstrap.js'
import {revisionPublish} from './revision-publish.js'
import {registerSource} from './source-register.js'
import {reviewRelay} from './review-relay.js'
import {pieces} from './pieces.js'
import {queuePublish} from './queue-publish.js'
import {splitPublish} from './split-publish.js'
import {ticket,queue,valid} from './queue.js'
const bytes=s=>Uint8Array.from(atob(s),x=>x.charCodeAt(0))
const enc=new TextEncoder()
export async function gate(request,env,manifest,html){
 const path=new URL(request.url).pathname
 const headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex'}
 const fail=status=>new Response(null,{status,headers})
 const hosted=await hostedRoutes(request,env);if(hosted)return hosted
 if(path==='/history-bootstrap')return historyBootstrap(request,env)
 if(path==='/source-register')return registerSource(request,env)
 if(path==='/review-relay')return reviewRelay(request,env)
 if(path==='/revision-publish')return revisionPublish(request,env)
 if(path==='/render-publish')return splitPublish(request,env,headers)
 if(path==='/queue-publish')return queuePublish(request,env,headers)
 if(path==='/pieces')return pieces(request,env,headers)
 if(path==='/scores'&&request.method==='POST'&&hostedPolicy(request,env)){
  const token=(request.headers.get('authorization')||'').replace(/^Bearer /,'')
  if(!await valid(token,env,'upload'))return fail(401)
  return admitMemberUpload(request,env,headers,{hosted:true})
 }
 if(path==='/scores'||path==='/score-job')return queue(request,env,headers)
 if(path==='/unlock'&&request.method==='POST'){
  if(!env.CHOIR_ACCESS||!env.CHOIR_UNWRAP)return fail(503)
  if(request.headers.get('content-type')!=='application/json'||Number(request.headers.get('content-length'))>1024)return fail(400)
  const data=await request.json().catch(()=>null)
  if(typeof data?.password!=='string'||data.password.length>128)return fail(401)
  const mac=await crypto.subtle.importKey('raw',crypto.getRandomValues(new Uint8Array(32)),{name:'HMAC',hash:'SHA-256'},false,['sign','verify'])
  const tag=await crypto.subtle.sign('HMAC',mac,enc.encode(env.CHOIR_ACCESS))
  const uploadTag=await crypto.subtle.sign('HMAC',mac,enc.encode(env.CHOIR_UPLOAD||''))
  const admin=env.CHOIR_UPLOAD&&await crypto.subtle.verify('HMAC',mac,uploadTag,enc.encode(data.password))
  if(!await crypto.subtle.verify('HMAC',mac,tag,enc.encode(data.password))&&!admin)return fail(401)
  const priv=await crypto.subtle.importKey('pkcs8',bytes(env.CHOIR_UNWRAP),{name:'RSA-OAEP',hash:'SHA-256'},false,['decrypt'])
  const raw=await crypto.subtle.decrypt('RSA-OAEP',priv,bytes(manifest.wrapped))
  return Response.json({key:btoa(String.fromCharCode(...new Uint8Array(raw))),files:manifest.files,listen:await ticket(env,'listen'),upload:admin?await ticket(env):null},{headers})
 }
 const route=path.slice(1).replace(/\.html$/,'')||'home'
 const page=(route==='requiescat'?'index':route==='harmony'?'long-tones':route)+'.html'
 if(!Object.hasOwn(manifest.files,page))return fail(404)
 return new Response(html,{headers:{...headers,'Content-Type':'text/html; charset=utf-8'}})
}

