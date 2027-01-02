import {test} from 'node:test';import assert from 'node:assert/strict';import fs from 'node:fs';import os from 'node:os';import path from 'node:path';import {execFileSync} from 'node:child_process';import {fileURLToPath,pathToFileURL} from 'node:url';
const here=path.dirname(fileURLToPath(import.meta.url));
test('generated local static template validates exact fixture identity and contextual escaping',async()=>{
 const root=fs.mkdtempSync(path.join(os.tmpdir(),'ueben-player-test-')),target=path.join(root,'private');
 try{
  execFileSync(process.execPath,[path.join(here,'build_protected_library.mjs'),target,'http://127.0.0.1:8765']);
  for(const name of fs.readdirSync(target)){
   const content=fs.readFileSync(path.join(target,name),'utf8');
   assert.ok(!content.includes('fixture-listen-capability')&&!content.includes('synthetic-member-only'));
  }
  const {catalogueEntries,playerDocument}=await import(pathToFileURL(path.join(target,'protected_player_data.mjs')));
  const {playerTemplate}=await import(pathToFileURL(path.join(target,'protected_template.mjs')));
  assert.ok(!playerTemplate.includes('offlineSave')&&!playerTemplate.includes('singen-access-v1')&&!playerTemplate.includes('/sealed/'));assert.ok(playerTemplate.includes('disposeProtectedPlayer'));
  const summary={id:'a'.repeat(64),title:"Original technical fixture's title",composer:'Technical fixture',parts:1,bpm:60};
  const piece={format:'Singen3000-1',sha256:summary.id,title:summary.title,composer:summary.composer,bpm:60,voices:['S'],starts:[0,1],printedBars:[1],beatTimes:[0],music:[[0,1,0,[69]]],marks:[[1,.8],[2,.8]],scores:[['iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jf5kAAAAASUVORK5CYII=',[0,1]]],audio:['SUQz'+'A'.repeat(100)]}; // metadata shape only, never decoded
  assert.deepEqual(catalogueEntries({pieces:[summary]}),[summary]);
  assert.throws(()=>catalogueEntries({pieces:[summary,summary]}));assert.throws(()=>catalogueEntries({pieces:[{...summary,title:'<script>'}]}));
  const html=playerDocument(playerTemplate,summary,piece);
  assert.ok(html.includes('fixture&#39;s title')&&html.includes('data:audio/mpeg;base64,SUQz')&&html.includes('connect-src data:'));
  assert.ok(!/@@\w+@@/.test(html));assert.throws(()=>playerDocument(playerTemplate,summary,{...piece,title:'<img onerror=alert(1)>'}));
  assert.throws(()=>playerDocument(playerTemplate,summary,{...piece,sha256:'b'.repeat(64)}));
  assert.throws(()=>playerDocument(playerTemplate,summary,{...piece,audio:['https://other.invalid/file.mp3']}));
  assert.throws(()=>playerDocument(playerTemplate,summary,{...piece,voices:['"><script>']}));
  assert.throws(()=>playerDocument(playerTemplate,summary,{...piece,beatTimes:[.5]}));
  // Unrecognized fields are never interpolated.
  assert.ok(!playerDocument(playerTemplate,summary,{...piece,untrusted:'DO-NOT-INJECT'}).includes('DO-NOT-INJECT'));
  assert.throws(()=>execFileSync(process.execPath,[path.join(here,'build_protected_library.mjs'),path.join(root,'foreign'),'https://example.invalid'],{stdio:'ignore'}));
 }finally{fs.rmSync(root,{recursive:true,force:true})}
});
