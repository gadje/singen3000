import {hostedRoutes} from '../worker/hosted-routes.js';
export default{async fetch(req,env){return await hostedRoutes(req,env)||new Response('legacy route unchanged')}}
