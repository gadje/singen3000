function reviewZones(line,history,bar,count,tolerance,timing){
 const latest=new Map(history.map(r=>[r.s,r]))
 const zones=Array.from({length:Math.ceil(count/4)},(_,i)=>({from:i*4+1,to:Math.min(count,i*4+4),notes:[],tested:0,bad:0}))
 for(const note of line){
  const b=bar(note.s)+1,z=zones[Math.floor((b-1)/4)],r=latest.get(note.s)
  const pitch=r?.uncertain?null:r?.pitch??null,onset=r?.uncertain?null:r?.onset??null
  const tested=pitch!==null||onset!==null
  const bad=Math.abs(pitch)>tolerance||Math.abs(onset)>timing
  z.notes.push({...note,bar:b,pitch,onset,tested,bad,attempted:!!r})
  if(tested)z.tested++
  if(bad)z.bad++
 }
 for(const z of zones){
  z.state=!z.tested?'empty':z.bad/z.tested>=.4?'work':z.bad?'mixed':z.tested<z.notes.length?'partial':'good'
 }
 return zones
}
// Each system shows note order. Horizontal spacing is for reading the corrections.
function reviewStaff(notes,clef,tolerance,timing,label){
 const ink='#282854',good='#087261',bad='#a32b58',muted='#74798e',early='#9b500e'
 const bottom=clef==='bass'?18:clef==='tenor'?23:30
 const position=m=>7*(Math.floor(m/12)-1)+[0,0,1,2,2,3,3,4,5,5,6,6][m%12]-bottom
 const top=Math.max(68,69+Math.max(...notes.map(n=>position(n.m)))*5-40)
 const base=top+40
 const low=Math.max(base+26,base+Math.max(...notes.map(n=>-position(n.m)))*5+23)
 const h=low+69,w=62+notes.length*88
 const path=(d,c=ink,width=1)=>'<path d="'+d+'" stroke="'+c+'" fill="none" stroke-width="'+width+'" stroke-linecap="round"/>'
 const text=(x,y,t,c=ink,size=13)=>'<text x="'+x+'" y="'+y+'" text-anchor="middle" fill="'+c+'" font-size="'+size+'" font-weight="600">'+t+'</text>'
 let svg='<svg xmlns="http://www.w3.org/2000/svg" width="'+w+'" height="'+h+'" viewBox="0 0 '+w+' '+h+'" style="display:block;font-family:system-ui,sans-serif" role="group" aria-label="Pitch and entry timing">'
 for(let i=0;i<5;i++)svg+=path('M6 '+(top+i*10)+'H'+(w-4),'#a5a9be')
 svg+='<g transform="translate(9 '+top+')">'
 if(clef==='bass'){
  svg+='<path fill="'+ink+'" d="M5 10C5 -2 27 -6 27 10C27 24 11 31 2 35C15 26 22 17 20 7C19 -1 8 1 7 8A4 4 0 1 1 5 10"/><circle cx="33" cy="5" r="2"/><circle cx="33" cy="15" r="2"/>'
 }else{
  svg+=path('M14 35C4 29 14 15 24 21C37 31 20 48 7 37C-9 22 33 4 17 -16C4 -4 23 30 21 47Q19 60 10 51',ink,2.4)
  svg+='<circle cx="12" cy="50" r="3.5" fill="'+ink+'"/>'
  if(clef==='tenor')svg+=text(17,68,'8',ink,11)
 }
 svg+='</g>'
 notes.forEach((n,j)=>{
  const x=100+j*88,step=position(n.m),y=base-step*5
  const p=n.pitch,t=n.onset,out=Math.abs(p)>tolerance,late=Math.abs(t)>timing
  const color=p===null?muted:out?bad:good
  const pitchLabel=p===null?(n.attempted?'Unclear':'—'):p===0?'0 st':(p>0?'↑ +':'↓ −')+Math.abs(p)+' st'
  const timeLabel=t===null?'—':t===0?'On time':Math.abs(t)+(Math.abs(t)===1?' beat':' beats')
  const direction=t===null||t===0?'':t<0?'early':'late'
  const desc='Bar '+n.bar+', '+label(n.m)+', '+(p===null?'no pitch':Math.abs(p)+' semitones '+(p>0?'sharp':p<0?'flat':'in tune'))+', '+timeLabel+' '+direction
  svg+='<g tabindex="0" role="button" data-index="'+j+'" aria-label="'+desc+'"><title>'+desc+'</title><rect x="'+(x-43)+'" y="2" width="86" height="'+(h-5)+'" rx="8" fill="transparent"/>'
  if(!j||notes[j-1].bar!==n.bar){
   svg+=text(x,16,'Bar '+n.bar,muted,12)
   svg+=path('M'+(x-43)+' '+top+'v40','#686c85',1.3)
  }
  for(let k=10;k<=step;k+=2)svg+=path('M'+(x-12)+' '+(base-5*k)+'h24')
  for(let k=-2;k>=step;k-=2)svg+=path('M'+(x-12)+' '+(base-5*k)+'h24')
  const down=step>=4
  svg+=path('M'+(x+(down?-6:6))+' '+y+'v'+(down?26:-26),color,1.6)
  svg+='<ellipse cx="'+x+'" cy="'+y+'" rx="7" ry="4.6" transform="rotate(-20 '+x+' '+y+')" fill="'+color+'"/>'
  const acc=label(n.m)[1]
  if(acc==='♭'||acc==='♯')svg+=text(x-17,y+5,acc,ink,18)
  if(out){
   const dir=p>0?-1:1,dy=dir*Math.min(23,7+Math.abs(p)*11)
   svg+=path('M'+(x+17)+' '+y+'v'+dy+'m-4 '+(-dir*5)+'l4 '+(dir*5)+'l4 '+(-dir*5),bad,2)
  }
  svg+=text(x,35,pitchLabel,color,14)+text(x,low+12,label(n.m),ink,14)+text(x,low+34,timeLabel,t===null?muted:late?early:good,12)+text(x,low+49,direction,late?early:good,12)+'</g>'
 })
 return svg+'</svg>'
}
