import {Miniflare} from 'miniflare';
import {fileURLToPath} from 'node:url';
import {randomBytes} from 'node:crypto';
const write=randomBytes(32).toString('hex'),read=randomBytes(32).toString('hex');
const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./preview-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',port:0,r2Buckets:{BUCKET:'preview-test'},bindings:{UEBEN_PREVIEW_ENABLED:'1',UEBEN_PREVIEW_WRITE_SECRET:write,UEBEN_PREVIEW_READ_SECRET:read}});
try{const url=await mf.ready;console.log(JSON.stringify({url:String(url).replace(/\/$/,''),write,read}));process.stdin.resume();await new Promise(r=>process.stdin.once('end',r));}finally{await mf.dispose();}
