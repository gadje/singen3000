// Twelve ticks per crotchet, so straight and triplet subdivisions are exact.
const groups={'4/4':[2,2,2,2],'3/4':[2,2,2],'6/8':[3,3],'5/8':[3,2],'7/8':[2,2,3]}
const pick=a=>a[Math.floor(Math.random()*a.length)]
function makeBar(metre,level){
 const beats=groups[metre],total=beats.reduce((s,n)=>s+n*6,0)
 const cells=[]
 let syncAt=-1
 // Vary the accent without always lengthening the offbeat.
 const kind=level===1&&Math.random()<.42?pick(['carry','weak','isolated']):null
 if(kind==='isolated'||kind==='weak'){
  const notes=[]
  let at=0
  const weakBeat=metre.endsWith('/4')&&kind==='weak'
  const focus=pick(beats.map((_,i)=>i).filter(i=>!i||i<beats.length-1||beats[i]===3))
  beats.forEach((size,group)=>{
   if(weakBeat){
    // Leave beat one empty. In 4/4 accent beats two and four.
    if(group%2===0)notes.push({at,d:12,group,rest:true})
    else if(metre==='3/4')notes.push({at,d:6,group},{at:at+6,d:6,group})
    else notes.push({at,d:6,group},{at:at+6,d:6,group,rest:true})
   }else{
    for(let i=0;i<size;i++){
     const rest=kind==='weak'?i===0:false
     notes.push({at:at+6*i,d:6,group,rest})
    }
   }
   at+=size*6
  })
  if(kind==='isolated'){
   const k=notes.findIndex(n=>n.group===focus)+1
   notes[k-1].rest=notes[k+1].rest=true
  }
  return {metre,total,notes,kind}
 }
 if(level===0){
  // Straight subdivisions begin on each pulse. Longer notes can span
  // whole groups from the downbeat, never across a stronger beat.
  for(let i=0;i<beats.length;i++){
   const n=beats[i]
   if(i===0&&Math.random()<.19){
    if(metre==='4/4'&&Math.random()<.25){cells.push([48]);break}
    if((metre==='3/4'||metre==='6/8')&&Math.random()<.35){cells.push([36]);break}
    if(n===2&&beats[1]===2){cells.push([24]);i++;continue}
   }
   cells.push(n===2?pick([[12],[6,6]]):pick([[18],[12,6],[6,6,6]]))
  }
 }else{
  const quavers={2:[[6,6]],3:[[6,6,6],[12,6],[6,12]]}
  const advanced={2:[[3,3,6],[6,3,3],[3,3,3,3],[4,4,4],[3,6,3]],3:[[3,3,6,6],[6,3,3,6],[6,6,3,3],[4,4,4],[3,6,3,6]]}
  const focus=Math.floor(Math.random()*beats.length)
  // Start a crotchet one quaver before a group boundary, carrying it
  // across the next strong pulse. Keep both sides in their metre groups.
  const cross=kind==='carry'?Math.floor(Math.random()*(beats.length-1)):-1
  for(let i=0;i<beats.length;i++){
   const n=beats[i]
   if(i===cross){
    const lead=n===2?[6]:pick([[6,6],[12]])
    syncAt=beats.slice(0,i+1).reduce((a,b)=>a+6*b,0)-6
    cells.push([...lead,12],beats[i+1]===2?[6]:[6,6])
    i++;continue
   }
   if(level===2&&i===focus&&n===2&&beats[i+1]===2&&Math.random()<.28){
    cells.push([6,12,6]);i++;continue
   }
   const cell=i!==focus&&Math.random()<.4?[6*n]:pick(level===2&&(i===focus||Math.random()<.35)?advanced[n]:quavers[n])
   cells.push(cell)
   if(n===3&&cell[0]===4)cells.push([6])
  }
 }
 let at=0
 const notes=cells.flatMap((cell,group)=>cell.map(d=>{
  const note={at,d,group};if(at===syncAt)note.sync=true;at+=d;return note
 }))
 if(at!==total)throw Error('Incomplete bar')
 return {metre,total,notes,kind}
}
function makePattern(metre,count,level,previous){
 // Compare audible onsets, since a trailing rest can look different but sound identical.
 const signature=bars=>bars.map(b=>b.notes.filter(n=>!n.rest).map(n=>n.at).join(',')).join('|')
 for(let attempt=0;attempt<80;attempt++){
  const bars=Array.from({length:count},()=>makeBar(metre,level))
  const candidates=bars.flatMap(b=>b.notes.length>1&&!b.notes.some(n=>n.rest)?b.notes.filter((n,i)=>{
   if(level===0)return i>0&&b.notes[i+1]?.group!==n.group
   return n.d!==4&&!n.sync
  }):[])
  if(!previous&&!candidates.length&&!bars.some(b=>b.notes.some(n=>n.rest)))continue
  if(candidates.length&&(!previous||Math.random()<.65))pick(candidates).rest=true
  if(!previous||signature(bars)!==signature(previous))return bars
 }
 throw Error('Could not vary rhythm')
}
function restSymbol(a,d,ink){
 let shape=''
 if(d>=24)shape='<rect x="-7" y="-6" width="14" height="6"/>'
 else if(d>=12)shape='<path d="M-5 -20 L6 -9 L0 0 L6 7 Q-6 2 0 15 Q-12 3 2 4 L-6 -4 L1 -13 Z"/>'
 else for(let j=0;j<(d===3?2:1);j++)shape+='<g transform="translate('+(-j*3)+' '+(j*9)+')"><path d="M-5 -10 Q1 -6 6 -14 L0 6 H-2 L3 -9 Q-3 -5 -5 -10"/><circle cx="-4" cy="-11" r="3.1"/></g>'
 if(d===18||d===36)shape+='<circle cx="11" cy="-5" r="2"/>'
 return '<g data-rest="'+d+'" transform="translate('+a+' 57)" fill="'+ink+'">'+shape+'</g>'
}
// A single time axis, with distinct beam groups on either side of the barline.
function staffPhrase(bars){
 const notes=bars.flatMap((bar,i)=>bar.notes.map(n=>({...n,at:n.at+i*bar.total,group:i+'-'+n.group})))
 return {...bars[0],notes,total:bars[0].total*bars.length}
}
function staffSpan(bar,count,minimum){
 const shortest=Math.min(...bar.notes.map(n=>n.d))
 return Math.max(minimum*(count===2?1.72:1),Math.ceil(bar.total*26/shortest))
}
function rhythmStaff(bars){
 const bar=staffPhrase(bars)
 const [num,den]=bar.metre.split('/'),ink='#2e285c'
 const left=47,span=staffSpan(bar,bars.length,238),width=left+span+21
 const x=t=>left+span*t/bar.total
 const line=(x,y,b,c,w=1,color=ink)=>'<path d="M'+x+' '+y+' L'+b+' '+c+'" stroke="'+color+'" stroke-width="'+w+'"/>'
 const text=(x,y,t,size=13)=>'<text x="'+x+'" y="'+y+'" text-anchor="middle" fill="'+ink+'" font-size="'+size+'" font-weight="bold">'+t+'</text>'
 const names={3:'semiquaver',4:'triplet quaver',6:'quaver',12:'crotchet',18:'dotted crotchet',24:'minim',36:'dotted minim',48:'semibreve'}
 let s='<svg viewBox="0 0 '+width+' 99" xmlns="http://www.w3.org/2000/svg" role="img" aria-label="'+(bars.length===2?'Bars 1 and 2':'Bar 1')+', '+bar.metre+', '+bar.notes.map(n=>names[n.d]+(n.rest?' rest':'')).join(', ')+'">'
 s+=line(4,57,width-4,57,1.3,'#9394b0')+line(4,37,4,77)+line(width-4,37,width-4,77,2)+text(21,54,num,20)+text(21,74,den,20)
 if(bars.length===2)s+='<g class="barline">'+line(x(bars[0].total)-13,37,x(bars[0].total)-13,77,1.35)+'</g>'
 const flags=n=>!n||n.rest?0:n.d===3?2:n.d<=6?1:0
 bar.notes.forEach((n,i)=>{
  const a=x(n.at),b=a+5.6,prev=bar.notes[i-1],next=bar.notes[i+1]
  if(n.rest){s+=restSymbol(a,n.d,ink);return}
  const before=prev?.group===n.group?flags(prev):0,after=next?.group===n.group?flags(next):0
  s+='<g data-hit="'+i+'"><ellipse cx="'+a+'" cy="57" rx="'+(n.d===48?8:6.3)+'" ry="4.65" transform="rotate(-17 '+a+' 57)" fill="'+ink+'"/>'
  if(n.d>=24)s+='<ellipse cx="'+a+'" cy="57" rx="3.9" ry="2.2" fill="white" transform="rotate(-20 '+a+' 57)"/>'
  if(n.d!==48)s+=line(b,56,b,23,1.6)
  if(n.d===18||n.d===36)s+='<circle cx="'+(a+11)+'" cy="52" r="2" fill="'+ink+'"/>'
  for(let j=1;j<=flags(n);j++){
   const h=24+(j-1)*7
   if(after>=j)s+=line(b-.7,h,x(next.at)+6.3,h,4)
   else if(before<j){
    if(j===2&&(before||after))s+=line(b,h,b+(after?8:-8),h,4)
    else s+='<path d="M'+b+' '+(h-1)+'q14 9 8 19q2 -9 -8 -13" fill="'+ink+'"/>'
   }
  }
  if(n.d===4&&!before)s+=text(b+span*4/bar.total,16,'3',15)
  s+='</g>'
 })
 return s+'<line class="cursor" x1="0" x2="0" y1="8" y2="79" stroke="#008877" stroke-width="2" visibility="hidden"/></svg>'
}
function compareHits(expected,heard,beat){
 const available=new Set(heard.map((_,i)=>i))
 const pairs=expected.flatMap((t,i)=>heard.map((h,j)=>({i,j,d:(h-t)/beat}))).sort((a,b)=>Math.abs(a.d)-Math.abs(b.d))
 const result=expected.map(()=>null)
 for(const {i,j,d} of pairs){
  if(Math.abs(d)>.34)break
  if(result[i]===null&&available.delete(j))result[i]=d
 }
 return {result,extras:available.size}
}
// Audio input is processed locally in short overlapping analyser snapshots.
function attacks(){
 let floor=.002,previous=0,last=-Infinity,peak=0
 return (rms,t)=>{
  const hit=t-last>.083&&rms>Math.max(.009,floor*2.35,previous*1.35,peak*.36)
  if(hit)last=t
  peak=Math.max(rms,peak*.92)
  floor+=.085*(rms-floor);previous=rms
  return hit
 }
}
