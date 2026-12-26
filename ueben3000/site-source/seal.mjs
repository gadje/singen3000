import {themed} from './theme.mjs'
import {addSinging} from './sing-build.mjs'
import {template} from './member-template.mjs'
import fs from 'node:fs'
import {randomBytes, publicEncrypt, createCipheriv} from 'node:crypto'
const key=randomBytes(32)
const wrapped=publicEncrypt({key:Buffer.from(fs.readFileSync('wrap.pub','utf8'),'base64'),type:'spki',format:'der',oaepHash:'sha256'},key).toString('base64')
const files={}
fs.rmSync('public/sealed',{recursive:true,force:true})
fs.mkdirSync('public/sealed',{recursive:true})
for (const name of [...fs.readdirSync('music',{recursive:true}),'member.html','long-tones.html','rhythm.html','melody.html','home.html']) {
 const source=['long-tones.html','rhythm.html','melody.html','home.html'].includes(name)?name:'music/'+(name==='member.html'?'brigg-fair.html':name)
 if(!fs.statSync(source).isFile())continue
 if(!/\.(html|webp|mp3|png)$/.test(name))throw Error('Unexpected file '+name)
 let data=fs.readFileSync(source)
 if(name==='member.html')data=Buffer.from(template(data.toString()))
 if(name==='rhythm.html'||name==='melody.html')data=Buffer.from(data.toString().replace('/*ENGINE*/',()=>[fs.readFileSync('metronome.js','utf8').split('const woodCache')[0],fs.readFileSync('rhythm.js','utf8'),...(name==='melody.html'?['tones.js','sing-engine.js','melody.js','melody-mode.js'].map(x=>fs.readFileSync(x,'utf8')):[]),fs.readFileSync('rhythm-ui.js','utf8')].join('\n')).replace('LOGO_DATA',fs.readFileSync('music/singen.webp').toString('base64')))
 else if(name==='long-tones.html')data=Buffer.from(data.toString().replace('/*ENGINE*/',()=>['sing-engine.js','tones.js','tones-ui.js'].map(x=>fs.readFileSync(x,'utf8')).join('\n')).replace('LOGO_DATA',fs.readFileSync('music/singen.webp').toString('base64')))
 else if(name.endsWith('.html')&&!['home.html','library.html','13-jan-deutschrap.html'].includes(name))data=Buffer.from(addSinging(data.toString()))
 if(name==='library.html'||name==='home.html')data=Buffer.from(data.toString().replace(/(src="|url\()([\w.-]+\.(?:png|webp))/g,(_,prefix,file)=>prefix+'data:image/'+file.split('.').pop()+';base64,'+fs.readFileSync('music/'+file).toString('base64')))
 if(['long-tones.html','rhythm.html','melody.html'].includes(name))data=Buffer.from(data.toString().replace('</style>',()=>fs.readFileSync('exercise-mobile.css','utf8')+'\n</style>'))
 if(name.endsWith('.html'))data=Buffer.from(themed(data.toString(),name))
 const iv=randomBytes(12),cipher=createCipheriv('aes-256-gcm',key,iv)
 cipher.setAAD(Buffer.from(name))
 const path='/sealed/'+randomBytes(18).toString('hex')+'.bin'
 fs.writeFileSync('public'+path,Buffer.concat([iv,cipher.update(data),cipher.final(),cipher.getAuthTag()]))
 files[name]=path
}
fs.writeFileSync('worker/manifest.json',JSON.stringify({wrapped,files}))
