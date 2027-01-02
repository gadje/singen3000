import {pieces} from '../worker/pieces.js';
import {hostedRoutes} from '../worker/hosted-routes.js';
export default{async fetch(req,env){if(new URL(req.url).pathname==='/pieces')return pieces(req,env,{'Cache-Control':'private, no-store'});return await hostedRoutes(req,env)||new Response('legacy route unchanged')}}
