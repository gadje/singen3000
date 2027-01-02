/** Experimental static Pages client contract. Explicit backend, memory-only roles.
 * No production backend configured here. Do not mount on the blank preview UI.
 */
const tokenFormat=/^[A-Za-z0-9._~-]{24,4096}$/;
const exact=(x,keys)=>x&&typeof x==='object'&&!Array.isArray(x)&&Object.keys(x).sort().join(',')===keys.slice().sort().join(',');
function validateOrigin(value,local){
  const u=new URL(value);if(u.username||u.password||u.pathname!=='/'||u.search||u.hash||!(u.protocol==='https:'||local===true&&u.protocol==='http:'&&['127.0.0.1','localhost'].includes(u.hostname)))throw Error('Explicit exact HTTPS backend origin required');return u.origin;
}
export class PracticeApi{
  #origin; #fetch; #clock; #session=null; #epoch=0;
  constructor({origin,fetcher=globalThis.fetch.bind(globalThis),clock=()=>Date.now(),localTest=false}){this.#origin=validateOrigin(origin,localTest);if(typeof fetcher!=='function')throw Error('No fetch');this.#fetch=fetcher;this.#clock=clock;}
  async #json(path,{method='GET',body=null,token=null,noContent=false,uploadFile=null}={}){
    const u=new URL(path,this.#origin);if(u.origin!==this.#origin||u.username||u.password)throw Error('Foreign backend destination');
    const headers={'Accept':'application/json'};if(body!==null)headers['Content-Type']='application/json';if(uploadFile){if(path!=='/v1/upload-score'||method!=='POST'||body!==null)throw Error('Invalid upload route');headers['Content-Type']='application/pdf';headers['X-Name']=encodeURIComponent(uploadFile.name);}if(token)headers['Authorization']='Bearer '+token;
    const r=await this.#fetch(u.href,{method,headers,body:uploadFile?uploadFile.blob:body===null?undefined:JSON.stringify(body),credentials:'omit',cache:'no-store',redirect:'error',referrerPolicy:'no-referrer',mode:'cors'});
    if(r.redirected||r.url&&r.url!==u.href)throw Error('Unexpected redirect');
    if(r.status===401){this.lock();throw Error('Session required');}if(!r.ok)throw Error('Backend response rejected');
    if(noContent){if(r.status!==204)throw Error('Unexpected logout receipt');return null;}
    if(!/^application\/json(?:;|$)/i.test(r.headers.get('content-type')||''))throw Error('Expected JSON response');
    return await r.json();
  }
  async unlock(password){
    this.lock();const epoch=this.#epoch;if(typeof password!=='string'||!password.length||password.length>128)throw Error('Invalid password input');
    // Password exists only as request input, never a URL parameter, saved preference or log.
    const v=await this.#json('/v1/session',{method:'POST',body:{password}});const now=this.#clock();if(epoch!==this.#epoch)throw Error('Unlock superseded');
    if(!exact(v,['listen','upload','expiresAt'])||typeof v.listen!=='string'||!tokenFormat.test(v.listen)||v.upload!==null&&(typeof v.upload!=='string'||!tokenFormat.test(v.upload)||v.upload===v.listen)||!Number.isSafeInteger(v.expiresAt)||v.expiresAt<=now||v.expiresAt>now+15*60*1000)throw Error('Invalid short-lived role response');
    this.#session={...v};return {canUpload:v.upload!==null,expiresAt:v.expiresAt};
  }
  #cap(role){const s=this.#session;if(!s||this.#clock()>=s.expiresAt){this.lock();throw Error('Session required');}if(!s[role])throw Error('Access role required');return s[role];}
  async #authorized(path,role){const epoch=this.#epoch,token=this.#cap(role);const value=await this.#json(path,{token});if(epoch!==this.#epoch)throw Error('Session superseded');this.#cap(role);return value;}
  async catalogue(){return this.#authorized('/v1/catalogue','listen');}
  async piece(id){if(typeof id!=='string'||!/^[A-Za-z0-9_-]{1,128}$/.test(id))throw Error('Invalid piece identity');return this.#authorized('/v1/piece?id='+encodeURIComponent(id),'listen');}
  async uploadQueue(){return this.#authorized('/v1/upload-queue','upload');}
  async uploadScore(blob,name){
    const epoch=this.#epoch,token=this.#cap('upload');
    if(!(blob instanceof Blob)||blob.type!=='application/pdf'||blob.size<20||blob.size>20*1024*1024||typeof name!=='string'||name.length>200||!/^.+\.pdf$/i.test(name)||/[\\/\x00-\x1f]/.test(name))throw Error('Choose a bounded PDF score');
    if(!(await blob.slice(0,8).text()).startsWith('%PDF-')||!(await blob.slice(Math.max(0,blob.size-2048)).text()).includes('%%EOF'))throw Error('PDF container appears incomplete');
    if(epoch!==this.#epoch)throw Error('Session superseded');this.#cap('upload');
    const result=await this.#json('/v1/upload-score',{method:'POST',token,uploadFile:{blob,name}});
    if(epoch!==this.#epoch)throw Error('Session superseded');this.#cap('upload');return result;
  }
  async logout(){const s=this.#session;this.lock();if(s&&s.expiresAt>this.#clock())await this.#json('/v1/logout',{method:'POST',token:s.listen,noContent:true});}
  lock(){this.#session=null;this.#epoch++;}
}
