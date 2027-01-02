/** Hosted ingress contract. Deliberately inactive unless operator configures
 * exact deployment and independently verified cutover receipt. This module
 * cannot create that receipt or turn on the scheduler.
 */
const HEX=/^[a-f0-9]{64}$/;
export function httpsOrigin(value){
 if(typeof value!=='string')return null;
 try{const u=new URL(value);const h=u.hostname.toLowerCase();if(h==='localhost'||h.endsWith('.invalid')||h.endsWith('.test')||h.endsWith('.example')||h.endsWith('.localhost')||['example.com','example.net','example.org'].some(x=>h===x||h.endsWith('.'+x)))return null;return u.protocol==='https:'&&u.origin===value&&!u.username&&!u.password&&!u.search&&!u.hash&&u.pathname==='/'?u.origin:null}catch{return null}
}
export function hostedPolicy(request,env){
 const front=httpsOrigin(env.UEBEN_MEMBER_FRONTEND_ORIGIN),back=httpsOrigin(env.UEBEN_MEMBER_API_ORIGIN);
 if(!front||!back||front===back||env.UEBEN_HOSTED_ROUTES_ENABLED!=='1'||env.UEBEN_HOSTED_PLATFORM!=='cloudflare-sites'||env.UEBEN_MEMBER_API_MODE!=='hosted'||env.UEBEN_MEMBER_STABLE_SLOT!=='1'||env.UEBEN_MEMBER_VISIBILITY_MODE!=='hosted'||env.UEBEN_REVISION_ENABLED!=='1')return null;
 const pins=[env.UEBEN_HOSTED_DEPLOYMENT_SHA,env.UEBEN_HOSTED_CUTOVER_SHA];
 if(!pins.every(x=>typeof x==='string'&&HEX.test(x)&&!/^0+$/.test(x))||new Set(pins).size!==pins.length)return null;
 const roles=[env.UEBEN_MEMBER_RATE_KEY,env.UEBEN_UPLOAD_INTAKE_SECRET,env.UEBEN_MEMBER_APPROVAL_SECRET,env.UEBEN_MEMBER_READBACK_SECRET,env.UEBEN_PUBLISH_SECRET,env.UEBEN_REVISION_SECRET,env.UEBEN_SOURCE_REGISTER_SECRET];
 const legacy=[env.CHOIR_ACCESS,env.CHOIR_UPLOAD,env.CHOIR_UNWRAP];
 if(!roles.every(x=>typeof x==='string'&&HEX.test(x))||!legacy.every(x=>typeof x==='string'&&x.length>0)||new Set([...roles,...legacy]).size!==roles.length+legacy.length)return null;
 if(!env.DB||!env.BUCKET||new URL(request.url).origin!==back)return null;
 if(env.UEBEN_HOSTED_INGRESS_MODE!==undefined&&env.UEBEN_HOSTED_INGRESS_MODE!=='runtime-cf'&&env.UEBEN_HOSTED_INGRESS_MODE!=='sites-edge-verified')return null;
 if(env.UEBEN_HOSTED_INGRESS_MODE==='sites-edge-verified'&&(!HEX.test(env.UEBEN_HOSTED_INGRESS_SHA||'')||/^0+$/.test(env.UEBEN_HOSTED_INGRESS_SHA)||pins.includes(env.UEBEN_HOSTED_INGRESS_SHA)||env.UEBEN_HOSTED_INGRESS_DEPLOYMENT_SHA!==pins[0]))return null;
 if(env.UEBEN_UPLOAD_INTAKE_ORIGIN&&env.UEBEN_UPLOAD_INTAKE_ORIGIN!==back)return null;
 return {front,back};
}
/** In a Cloudflare Sites worker, cf is runtime-provided, not an HTTP header.
 * The alternate Sites dispatch mode must independently prove that CF-Connecting-IP is sanitized for the exact deployment and pin its receipt.
 * No x-forwarded-for, client-supplied user id, or fallback global identifier.
 */
export function trustedCloudflareClient(request,env){
 const cf=request.cf;const runtime=cf&&typeof cf.colo==='string'&&/^[A-Z]{3}$/.test(cf.colo);
 // Sites dispatch can omit cf metadata. Allow the provider-controlled edge
 // header only after actual external spoof probes independently verified
 // this exact deployment and the operator pinned its ingress receipt.
 const verifiedEdge=env&&env.UEBEN_HOSTED_INGRESS_MODE==='sites-edge-verified'&&hostedPolicy(request,env)!==null;
 if(!runtime&&!verifiedEdge)return null;
 const ip=request.headers.get('cf-connecting-ip');
 if(!ip||ip.length>45||!/^[a-fA-F0-9:.]+$/.test(ip))return null;
 if(ip.includes(':')){
  // WHATWG URL validates IPv6 literals and produces a normalized address.
  try{const u=new URL('https://['+ip+']');if(!u.hostname.startsWith('['))return null;return 'cf:'+u.hostname.toLowerCase()}catch{return null}
 }
 const parts=ip.split('.');
 if(parts.length!==4||!parts.every(x=>/^(0|[1-9]\d{0,2})$/.test(x)&&Number(x)<=255))return null;
 return 'cf:'+parts.join('.');
}
export function hostedAllowed(request,env,hosted){return hosted===true&&hostedPolicy(request,env)!==null}


// Recovery is a separate owner-private service. Do not copy encrypted review
// evidence or the reviewer's credentials to the public member backend.
export function hostedRecoveryAllowed(request,env,hosted){
 const origin=httpsOrigin(env.UEBEN_RECOVERY_ORIGIN);
 const pins=[env.UEBEN_RECOVERY_DEPLOYMENT_SHA,env.UEBEN_RECOVERY_OWNER_SHA];
 const roles=[env.UEBEN_REVIEW_WORKER_SECRET,env.UEBEN_REVIEW_DOT_SECRET];
 return hosted===true&&env.UEBEN_RECOVERY_ENABLED==='1'&&env.UEBEN_RECOVERY_MODE==='hosted'&&
  !!origin&&new URL(request.url).origin===origin&&!request.headers.has('origin')&&
  pins.every(x=>typeof x==='string'&&HEX.test(x)&&!/^0+$/.test(x))&&new Set(pins).size===2&&
  roles.every(x=>typeof x==='string'&&HEX.test(x))&&new Set(roles).size===2&&
  typeof env.UEBEN_RECOVERY_OWNER_SPKI==='string'&&env.UEBEN_RECOVERY_OWNER_SPKI.length>0&&!!env.DB&&!!env.BUCKET;
}
