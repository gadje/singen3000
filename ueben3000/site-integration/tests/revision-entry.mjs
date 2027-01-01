import {revisionPublish} from '../worker/revision-publish.js';
import {pieces} from '../worker/pieces.js';
export default {fetch:(req,env)=>new URL(req.url).pathname==='/revision-publish'?revisionPublish(req,env):pieces(req,env,{'Cache-Control':'no-store'})};
