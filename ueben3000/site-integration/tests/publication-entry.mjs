import {gate} from '../worker/access.js';
import {fixture} from './member-fixture-generated.mjs';
export default {fetch(req,env){const path=new URL(req.url).pathname;
 if(path===fixture.manifest.files['member.html'])return new Response(Uint8Array.from(atob(fixture.encrypted),c=>c.charCodeAt(0)),{headers:{'Cache-Control':'private, no-store','Content-Type':'application/octet-stream'}});
 return gate(req,env,fixture.manifest,fixture.html);
}};
