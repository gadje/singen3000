/** Machine-only canonical publication readback, before member-slot approval.
 * Same exact immutable bytes check; never uses a real choir password or
 * makes unapproved candidates member-visible.
 */
import {hostedAllowed} from './hosted-policy.js';
import {HEX,sha,readExact,readManifest,manifestPath,MANIFEST_MAX,streamSplitPlayer} from './split-storage.js';
import {checkMetadata} from './pieces.js';
const enc=new TextEncoder();
const headers={'Cache-Control':'private, no-store','X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer'};
const send=status=>new Response(null,{status,headers});
export async function publicationReadback(req,env,{hosted=false}={}){
 const u=new URL(req.url);
 if(!hostedAllowed(req,env,hosted)||u.pathname!=='/worker-publication-readback'||req.method!=='GET'||req.headers.has('origin')||u.searchParams.size!==2)return send(403);
 const s=env.UEBEN_PUBLISH_SECRET,m=/^Bearer ([a-f0-9]{64})$/.exec(req.headers.get('authorization')||'');
 if(!HEX.test(s||'')||!m||[env.UEBEN_MEMBER_APPROVAL_SECRET,env.UEBEN_MEMBER_READBACK_SECRET,env.UEBEN_UPLOAD_INTAKE_SECRET,env.UEBEN_MEMBER_RATE_KEY,env.CHOIR_ACCESS,env.CHOIR_UPLOAD,env.CHOIR_UNWRAP].includes(s))return send(401);
 const k=await crypto.subtle.importKey('raw',crypto.getRandomValues(new Uint8Array(32)),{name:'HMAC',hash:'SHA-256'},false,['sign','verify']);
 const tag=await crypto.subtle.sign('HMAC',k,enc.encode(s));if(!await crypto.subtle.verify('HMAC',k,tag,enc.encode(m[1])))return send(401);
 const id=u.searchParams.get('source'),packageHash=u.searchParams.get('package');
 if(!HEX.test(id||'')||!HEX.test(packageHash||''))return send(400);
 try{
  if(!await env.DB.prepare("SELECT id FROM score_queue WHERE id=? AND status='Published'").bind(id).first())return send(404);
  const p=await env.BUCKET.get('players/'+id);if(!p||p.customMetadata?.storage!=='split-v1')return send(404);
  const slot=await env.DB.prepare('SELECT package_hash FROM player_slots WHERE source=?').bind(id).first(),current=slot?.package_hash||p.customMetadata.packageHash;
  if(current!==packageHash||(!slot&&await sha(await readExact(p,MANIFEST_MAX))!==packageHash))return send(409);
  const ob=await env.BUCKET.get(manifestPath(id,packageHash)),d=await readManifest(ob,id,packageHash);checkMetadata(d.metadata);
  return streamSplitPlayer(await env.BUCKET.get(manifestPath(id,packageHash)),env.BUCKET,id,headers,packageHash);
 }catch{return send(503)}
}
