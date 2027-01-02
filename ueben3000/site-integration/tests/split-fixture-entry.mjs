import {gate} from '../worker/access.js';
export default {fetch(request,env){return gate(request,env,{files:{}},'');}};
