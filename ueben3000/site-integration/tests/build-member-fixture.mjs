import fs from 'node:fs';
import {fileURLToPath} from 'node:url';
import {randomBytes,generateKeyPairSync,publicEncrypt,createCipheriv} from 'node:crypto';
const here=fileURLToPath(new URL('.',import.meta.url));
export async function buildMemberFixture(){
 const previous=process.cwd();
 try{
  process.chdir(fileURLToPath(new URL('../../site-source/',import.meta.url)));
  const {addSinging}=await import('../../site-source/sing-build.mjs');
  const {themed}=await import('../../site-source/theme.mjs');
  const template=themed(addSinging(fs.readFileSync('member-base.html','utf8')),'member.html');
  if(template.includes('const samples={}')===false||template.length>150000)throw Error('Non-generic member template');
  const [head,menu]=fs.readFileSync('theme.html','utf8').split('<!--menu-->');
  const source=fs.readFileSync('worker/pieces.js','utf8');
  const html=fs.readFileSync('worker/gate.html','utf8').replace('<main>',()=>head+'<main class="unlock">').replace('<strong>Singen3000</strong>',label=>'<div class="appearanceRow">'+label+menu+'</div>').replace('/*VALIDATOR*/',()=> 'const checkPiece='+source.slice(source.indexOf('function checkPiece'),source.indexOf('export async function pieces'))+';');
  const key=randomBytes(32),iv=randomBytes(12),cipher=createCipheriv('aes-256-gcm',key,iv);
  cipher.setAAD(Buffer.from('member.html'));
  const encrypted=Buffer.concat([iv,cipher.update(template),cipher.final(),cipher.getAuthTag()]).toString('base64');
  const {privateKey,publicKey}=generateKeyPairSync('rsa',{modulusLength:2048});
  const unwrap=privateKey.export({type:'pkcs8',format:'der'}).toString('base64');
  const manifest={wrapped:publicEncrypt({key:publicKey,oaepHash:'sha256'},key).toString('base64'),files:{'member.html':'/sealed/member-fixture.bin'}};
  fs.writeFileSync(here+'member-fixture-generated.mjs','export const fixture='+JSON.stringify({manifest,html,encrypted})+';');
  return {unwrap,password:randomBytes(16).toString('hex')};
 }finally{process.chdir(previous)}
}
