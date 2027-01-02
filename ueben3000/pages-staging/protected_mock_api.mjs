/** Explicitly synthetic-only protected API boundary test adapter.
 * It is NOT a deployed auth provider or a replacement for existing protected
 * score storage. Real session storage, password verification and rate limits
 * need separate server-side implementation, review and permission.
 */
import {randomBytes} from 'node:crypto';
const exact=(x,keys)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(',')===keys.slice().sort().join(',');
const roleToken=/^[a-f0-9]{64}$/;
const routes={'/v1/session':'POST','/v1/logout':'POST','/v1/catalogue':'GET','/v1/piece':'GET','/v1/upload-queue':'GET'};
function origin(value){const u=new URL(value);if(!['http:','https:'].includes(u.protocol)||u.username||u.password||u.pathname!=='/'||u.search||u.hash)throw Error('Explicit test origin required');return u.origin;}
export function createSyntheticPracticeApi({syntheticOnly,frontendOrigin,backendOrigin,authenticate,allowAttempt,catalogue,piece,uploadQueue,now=()=>Date.now(),ttlMs=600000}){
 if(syntheticOnly!==true||typeof authenticate!=='function'||typeof allowAttempt!=='function'||typeof catalogue!=='function'||typeof piece!=='function'||typeof uploadQueue!=='function'||!Number.isSafeInteger(ttlMs)||ttlMs<1||ttlMs>900000)throw Error('Synthetic fixture config required');
 const front=origin(frontendOrigin),back=origin(backendOrigin);if(front===back)throw Error('Distinct synthetic fixture origins required');
 const sessions=new Map(),tokens=new Map();
 const headers={'Cache-Control':'private, no-store','Vary':'Origin','Access-Control-Allow-Origin':front,'X-Content-Type-Options':'nosniff','Referrer-Policy':'no-referrer','X-Robots-Tag':'noindex'};
 const response=(status,body=null,extra={})=>body===null?new Response(null,{status,headers:{...headers,...extra}}):Response.json(body,{status,headers:{...headers,...extra}});
 function revoke(group){const list=sessions.get(group)||[];for(const t of list)tokens.delete(t);sessions.delete(group);}
 function cleanup(){for(const [token,x] of tokens)if(x.expiresAt<=now())revoke(x.group);}
 function issue(admin){const group=randomBytes(32).toString('hex'),expiresAt=now()+ttlMs;let listen=randomBytes(32).toString('hex'),upload=admin?randomBytes(32).toString('hex'):null;tokens.set(listen,{group,role:'listen',expiresAt});if(upload)tokens.set(upload,{group,role:'upload',expiresAt});sessions.set(group,upload?[listen,upload]:[listen]);return {listen,upload,expiresAt};}
 function cap(request,role){const h=request.headers.get('authorization')||'';const m=/^Bearer ([a-f0-9]{64})$/.exec(h);if(!m||!roleToken.test(m[1]))return null;const token=tokens.get(m[1]);return token&&token.expiresAt>now()&&(!role||token.role===role)?token:null;}
 async function body(request){if(!/^application\/json(?:;|$)/i.test(request.headers.get('content-type')||''))return null;if(!request.body)return null;const reader=request.body.getReader(),decoder=new TextDecoder();let size=0,value='';for(;;){const {done,value:chunk}=await reader.read();if(done)break;size+=chunk.byteLength;if(size>1024){await reader.cancel();return null;}value+=decoder.decode(chunk,{stream:true});}value+=decoder.decode();try{return JSON.parse(value)}catch{return null;}}
 return async function handler(request,{trustedClientId}={}){
  const u=new URL(request.url);if(u.origin!==back||request.headers.get('origin')!==front)return new Response(null,{status:403,headers:{'Cache-Control':'no-store','Vary':'Origin'}});
  const path=u.pathname;if(!Object.hasOwn(routes,path))return response(404);cleanup();
  if(request.method==='OPTIONS'){
    const method=request.headers.get('access-control-request-method'),names=(request.headers.get('access-control-request-headers')||'').toLowerCase().split(',').map(s=>s.trim()).filter(Boolean);
    if(method!==routes[path]||names.some(n=>!['authorization','content-type','accept'].includes(n)))return response(403);
    return response(204,null,{'Access-Control-Allow-Methods':routes[path],'Access-Control-Allow-Headers':'Authorization, Content-Type, Accept','Access-Control-Max-Age':'60'});
  }
  if(request.method!==routes[path])return response(405);
  if(path!=='/v1/piece'&&u.search)return response(400);
  if(path==='/v1/session'){
    // Client identity must be supplied by trusted ingress, not request headers.
    if(typeof trustedClientId!=='string'||!trustedClientId||!await allowAttempt(trustedClientId))return response(429);
    const v=await body(request);if(!exact(v,['password'])||typeof v.password!=='string'||v.password.length<1||v.password.length>128)return response(400);
    const access=await authenticate(v.password);if(access!=='listen'&&access!=='admin')return response(401);return response(200,issue(access==='admin'));
  }
  if(path==='/v1/logout'){const s=cap(request);if(!s)return response(401);revoke(s.group);return response(204);}
  if(path==='/v1/upload-queue'){if(!cap(request,'upload'))return response(403);return response(200,await uploadQueue());}
  if(!cap(request,'listen'))return response(401);
  if(path==='/v1/catalogue')return response(200,await catalogue());
  if(u.searchParams.size!==1||!u.searchParams.has('id')||!/^[A-Za-z0-9_-]{1,128}$/.test(u.searchParams.get('id')))return response(400);
  const item=await piece(u.searchParams.get('id'));return item==null?response(404):response(200,item);
 };
}
