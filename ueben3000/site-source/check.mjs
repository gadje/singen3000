import app from './dist/server/index.js'
import fs from 'node:fs'
import assert from 'node:assert/strict'
const env=JSON.parse(fs.readFileSync(0,'utf8'))
const get=(p,opts={})=>app.fetch(new Request('https://test.local/'+p,opts),env)
const auth=password=>get('unlock',{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify({password})})
assert.equal((await auth('')).status,401)
assert.equal((await auth(env.CHOIR_ACCESS.toLowerCase())).status,401)
const {key,files}=await (await auth(env.CHOIR_ACCESS)).json()
const k=await crypto.subtle.importKey('raw',Buffer.from(key,'base64'),'AES-GCM',false,['decrypt'])
for(const [file,path] of Object.entries(files)){
 const res=await get(file)
 if(file.endsWith('.html')){
  assert.match(await res.text(),/Choir password/)
  assert.match(await (await get(file.slice(0,-5))).text(),/Choir password/)
 }else assert.equal(res.status,404)
 const b=fs.readFileSync('dist/client'+path)
 const data=Buffer.from(await crypto.subtle.decrypt({name:'AES-GCM',iv:b.subarray(0,12),additionalData:new TextEncoder().encode(file)},k,b.subarray(12)))
 if(file==='library.html')assert.equal((data.toString().match(/<article>/g)||[]).length,4)
 else assert.ok(data.equals(fs.readFileSync('music/'+file)),file)
}
console.log('Verified',Object.keys(files).length,'assets and all access checks')
