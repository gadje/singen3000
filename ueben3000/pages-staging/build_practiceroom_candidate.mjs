/** Assemble a local, code-only HTTPS deployment candidate. No publish command,
 * credentials, private source bytes or rendered audio. Review generic-exercise
 * access before any actual public release. */
import fs from 'node:fs';import path from 'node:path';import {execFileSync} from 'node:child_process';import {fileURLToPath} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url));
const [outArg,front,back,...rest]=process.argv.slice(2);
const publicExercises=rest.length===1&&rest[0]==='--public-exercises';
if((rest.length&&!publicExercises)||!outArg||!front||!back)throw Error('Usage: build_practiceroom_candidate.mjs NEW_DIRECTORY EXACT_FRONTEND_HTTPS EXACT_API_HTTPS [--public-exercises (requires deliberate audience approval)]');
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
// GitHub Pages cannot enforce access on static exercise files. Keep them on
// the already password-protected service unless public access is explicitly
// approved. The local room pages retain navigation and the same exact routes.
if(!publicExercises)for(const [slug,title] of [['harmony','Harmony'],['rhythm','Rhythm'],['melody','Melody']]){
 const dest=path.join(out,slug,'index.html');
 const html=`<!doctype html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><meta name="referrer" content="no-referrer"><meta http-equiv="Content-Security-Policy" content="default-src 'none'; style-src 'unsafe-inline'; base-uri 'none'; form-action 'none'"><title>Üben3000 · ${title}</title><style>body{background:#f6eff6;color:#24244e;font:16px/1.5 system-ui,sans-serif;margin:0}main{max-width:680px;margin:32px auto;padding:24px}a{color:inherit}section{background:white;border-radius:20px;padding:24px;margin-top:24px}</style></head><body><main><a href="../">← Üben3000</a><section><h1>${title}</h1><p>The exercise remains on the existing password-protected rehearsal service.</p><a id="protected-exercise" href="${back}/${slug}" target="_blank" rel="noopener noreferrer">Open ${title}</a></section></main></body></html>`;
 fs.writeFileSync(dest,html);
}
console.log(publicExercises?'Local candidate with explicitly selected public generic exercises; no publication.':'Local candidate preserving protected exercise and legacy recording access; no publication.');
