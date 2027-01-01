import {registerSource} from '../worker/source-register.js';
import {splitPublish} from '../worker/split-publish.js';
import {revisionPublish} from '../worker/revision-publish.js';
import {pieces} from '../worker/pieces.js';
export default {fetch(req,env){const path=new URL(req.url).pathname,headers={'Cache-Control':'private, no-store'};return path==='/source-register'?registerSource(req,env):path==='/render-publish'?splitPublish(req,env,headers):path==='/revision-publish'?revisionPublish(req,env):path==='/pieces'?pieces(req,env,headers):new Response(null,{status:404});}};
