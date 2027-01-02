import {memberApi} from '../worker/member-api.js';
import {memberVisibility} from '../worker/member-visibility.js';
export default{fetch(req,env){return new URL(req.url).pathname==='/member-visibility'?memberVisibility(req,env,{localSynthetic:true}):memberApi(req,env,{localSynthetic:true,trustedClientId:'miniflare-visibility-fixture'});}};
