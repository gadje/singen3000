import {reviewRelay} from '../worker/review-relay.js';
import {reviewRecovery} from '../worker/review-recovery.js';
export default{fetch(req,env){return new URL(req.url).pathname==='/review-recovery'?reviewRecovery(req,env,{localSynthetic:true}):reviewRelay(req,env)}};
