import fs from 'node:fs'
const [head,menu]=fs.readFileSync('theme.html','utf8').trim().split('<!--menu-->')
export function themed(html,name){
 const replace=(marker,content)=>{
  if(!html.includes(marker))throw Error('Missing theme anchor in '+name+' '+marker)
  html=html.replace(marker,()=>content)
 }
 replace('</style>','</style>'+head)
 if(name==='home.html')replace('<button id="switch">',menu+'<button id="switch">')
 else if(['long-tones.html','rhythm.html','melody.html','library.html'].includes(name)){
  const back=html.match(/<a[^>]*href="\/"[^>]*>[^<]*<\/a>/)[0]
  replace(back,'<div class="appearanceRow">'+back+menu+'</div>')
 }else{
  const link='<a id="library" href="/library">Music Library</a>'
  replace(link,'')
  replace('<div class="deck">','<div class="appearanceRow">'+link+menu+'</div><div class="deck">')
 }
 return html
}
