import {memberApi} from '../worker/member-api.js';
import {uploadIntake} from '../worker/member-upload.js';
// Only the isolated fixture can supply this literal trusted identity.
export default{fetch(req,env){return new URL(req.url).pathname==='/worker-upload-intake'?uploadIntake(req,env,{localSynthetic:true}):memberApi(req,env,{localSynthetic:true,trustedClientId:'miniflare-isolated-client'});}};
