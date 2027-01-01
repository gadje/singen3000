import {preview} from '../worker/preview.js';
import {previewPage} from '../worker/preview-page.js';
import {previewScript} from './preview-script-generated.mjs';
export default {fetch(req,env){const path=new URL(req.url).pathname;return path==='/preview-data'?preview(req,env):['/preview','/preview.js','/preview.css'].includes(path)?previewPage(path,env,previewScript):new Response(null,{status:404});}};
