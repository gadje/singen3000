import {memberApi} from '../worker/member-api.js';
// Only the isolated fixture can supply this literal trusted identity.
export default{fetch(req,env){return memberApi(req,env,{localSynthetic:true,trustedClientId:'miniflare-isolated-client'});}};
