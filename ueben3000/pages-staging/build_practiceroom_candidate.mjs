/** Assemble a local, code-only HTTPS deployment candidate. No publish command,
 * credentials, private source bytes or rendered audio. Review generic-exercise
 * access before any actual public release. */
import fs from 'node:fs';import path from 'node:path';import {execFileSync} from 'node:child_process';import {fileURLToPath} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url));
const [outArg,front,back,...rest]=process.argv.slice(2);
if(rest.length||!outArg||!front||!back)throw Error('Usage: build_practiceroom_candidate.mjs NEW_DIRECTORY EXACT_FRONTEND_HTTPS EXACT_API_HTTPS');
const out=path.resolve(outArg);if(fs.existsSync(out))throw Error('Refuse to replace an existing directory');
const run=(script,args)=>execFileSync(process.execPath,[path.join(here,script),...args],{stdio:'inherit'});
// Validate/build library first in a separate directory; no partial deployment.
const lib=out+'-library-build';if(fs.existsSync(lib))throw Error('Disposable library build directory already exists');
run('build_protected_library.mjs',[lib,back,'--hosted',front]);
run('build_preview.mjs',[out]);
fs.rmSync(path.join(out,'library'),{recursive:true});fs.renameSync(lib,path.join(out,'library'));
const label='<div role="note" style="font-size:.85em;margin:10px 0;color:inherit">Local preview · generic practice exercises · protected library not connected</div>';
for(const file of ['index.html','harmony/index.html','rhythm/index.html','melody/index.html']){
 const dest=path.join(out,file);let s=fs.readFileSync(dest,'utf8');
 if(!s.includes(label))throw Error('Invalid generic template');
 s=s.replace(label,'').replace('<b id="mode">Local preview</b>','<b id="mode">Practice room</b>');
 if(/singen-access-v1|\/unlock|\/sealed\//.test(s))throw Error('Legacy auth or protected asset present');fs.writeFileSync(dest,s);
}
console.log('Local full static candidate assembled; no publication.');
