import {Miniflare} from 'miniflare';
import {fileURLToPath} from 'node:url';
import {randomBytes} from 'node:crypto';
import {buildMemberFixture} from './build-member-fixture.mjs';
import {SLOT_DDL,REVISION_DDL} from '../worker/revision-publish.js';
const source=randomBytes(32).toString('hex'),publish=randomBytes(32).toString('hex'),revision=randomBytes(32).toString('hex'),member=await buildMemberFixture(),listen=member.unwrap;
const mf=new Miniflare({modules:true,modulesRules:[{type:'ESModule',include:['**/*.js','**/*.mjs'],fallthrough:true}],scriptPath:fileURLToPath(new URL('./publication-entry.mjs',import.meta.url)),compatibilityDate:'2026-07-30',port:0,d1Databases:{DB:'publication-test'},r2Buckets:{BUCKET:'publication-test'},bindings:{UEBEN_SOURCE_REGISTER_SECRET:source,UEBEN_PUBLISH_SECRET:publish,UEBEN_REVISION_SECRET:revision,CHOIR_UNWRAP:listen,CHOIR_ACCESS:member.password,UEBEN_REVISION_ENABLED:'1'}});
try{const db=await mf.getD1Database('DB');await db.prepare(SLOT_DDL).run();await db.prepare(REVISION_DDL).run();await db.prepare('CREATE TABLE score_queue (id TEXT PRIMARY KEY,name TEXT,created INTEGER,status TEXT,job_key TEXT,note TEXT)').run();const url=await mf.ready;console.log(JSON.stringify({url:String(url).replace(/\/$/,''),source,publish,revision,listen,password:member.password}));process.stdin.resume();await new Promise(r=>process.stdin.once('end',r));}finally{await mf.dispose();}
