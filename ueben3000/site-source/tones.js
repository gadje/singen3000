const ranges={Bass:[41,60],Tenor:[50,69],Alto:[55,72],Soprano:[60,77]}
const intervals={Unison:0,'Minor third':3,'Major third':4,'Perfect fifth':7,'Minor sixth':8,'Major sixth':9}
const parts=['Root','Third','Fifth','Sixth','Seventh','Ninth']
const extensions={
 'Eleventh':[17,10,'11'],'♯11':[18,10,'maj7(♯11)'],
 '♭9':[13,8,'7(♭9)'],'♯9':[15,8,'7(♯9)'],
 '♭5':[6,4,'7(♭5)'],'♭13':[20,12,'7(♭13)']
}
function chordParts(quality){
 return [...parts,quality==='Major'?'♯11':'Eleventh',...(quality==='Dominant 7'?['♭9','♯9','♭5','♭13']:[])]
}
const pitchName=m=>['C','D♭','D','E♭','E','F','F♯','G','A♭','A','B♭','B'][m%12]
const nameOf=m=>pitchName(m)+(Math.floor(m/12)-1)
// Spell a root and target together so a third always reads as a third.
function spell(root,target,steps){
 const letters='CDEFGAB',white=[0,2,4,5,7,9,11]
 const variants=[]
 for(let i=0;i<7;i++){
  const j=(i+steps+14)%7
  const accidental=(m,k)=>(m-white[k]+18)%12-6
  const a=accidental(root,i),b=accidental(target,j)
  if(Math.abs(a)>1||Math.abs(b)>1)continue
  const label=(k,n)=>letters[k]+['♭','','♯'][n+1]
  const r=label(i,a),t=label(j,b)
  variants.push({cost:Math.abs(a)+Math.abs(b)+(r===pitchName(root)?0:.3)+(t===pitchName(target)?0:.2),
   root:r,full:r+(Math.floor((root-a)/12)-1),sung:t+(Math.floor((target-b)/12)-1)})
 }
 return variants.sort((a,b)=>a.cost-b.cost)[0]
}
function harmony(quality,part){
 const minor=quality==='Minor',dom=quality==='Dominant 7'
 const third=minor?3:4,seventh=minor||dom?10:11
 if(extensions[part]){
  const [offset,steps,suffix]=extensions[part]
  const degrees=part==='♭5'?[0,third,offset,seventh]:[0,third,7,seventh,offset]
  return {offset,steps,degrees,label:(minor?'m':'')+suffix}
 }
 const offset=[0,third,7,9,seventh,14][parts.indexOf(part)]
 const degrees=[0,third,7]
 if(dom||offset>=10)degrees.push(seventh)
 if(offset===9||offset===14)degrees.push(offset)
 const suffix=offset===14?'9':offset===9?(dom?'13':'6'):degrees.length===4?'7':''
 return {offset,degrees,label:(dom?'':minor?'m':suffix==='7'||suffix==='9'?'maj':'')+suffix}
}
// Try inversions of the complete harmony, dropping the second voice from
// the top before leaving out the singer. Keep low intervals open.
function voicing(root,degrees,offset,target){
 let best,score=Infinity
 for(let bottom=34;bottom<=64;bottom++){
  const close=degrees.map(d=>bottom+((root+d-bottom)%12+12)%12).sort((a,b)=>a-b)
  if(close[0]!==bottom)continue
  for(const drop of [true,false]){
   const notes=close.slice()
   if(drop)notes[notes.length-2]-=12
   notes.sort((a,b)=>a-b)
   const sung=notes.find(n=>n%12===target%12)
   const rest=notes.filter(n=>n!==sung)
   // The singer supplies the root when offset is zero. Otherwise keep
   // the root below them, even when that takes it below the usual D2 floor.
   if(offset){
    const i=rest.findIndex(n=>n%12===root%12)
    while(rest[i]>target)rest[i]-=12
    rest.sort((a,b)=>a-b)
   }
   if(rest.some(n=>n>77||n<38&&(n%12!==root%12||n+12<=target)))continue
   const full=[...rest,target].sort((a,b)=>a-b)
   let cost=Math.abs(sung-target)*.7+Math.abs(rest.reduce((a,b)=>a+b)/rest.length-57)*.55
   if(!drop&&degrees.length>=4)cost+=5
   if(full[0]%12!==root%12)cost+=4
   for(let i=1;i<full.length;i++){
    const gap=full[i]-full[i-1]
    if(gap<3)cost+=full[i-1]<53?18:5
    if(gap<5&&full[i-1]<48)cost+=11
    cost+=Math.max(0,gap-12)
   }
   if(cost<score){score=cost;best=rest}
  }
 }
 return best
}
function exercise(level,target,interval,direction,quality,part){
 if(level===0)return {target,back:[target],title:'Unison',prompt:'Match the note and hold a steady vowel.'}
 if(level===1){
  const delta=intervals[interval]*(direction==='Above'?1:-1),root=target-delta
  const names=spell(root,target,Math.sign(delta)*(Math.abs(delta)<=4?2:Math.abs(delta)===7?4:5))
  return {target,reference:names.full,sung:names.sung,back:[root],title:delta?interval+' '+direction.toLowerCase()+' '+names.full:'Unison with '+nameOf(root),prompt:'Listen to the root, then add your note.'}
 }
 const {degrees,offset,label,steps}=harmony(quality,part),root=target-offset
 const names=spell(root,target,steps??[0,2,4,5,6,8][parts.indexOf(part)])
 const chord=names.root+label
 return {target,root,rootName:names.root,sung:names.sung,back:voicing(root,degrees,offset,target),title:part+' of '+chord,prompt:'Fill in the missing '+part.toLowerCase()+' and listen to the blend.'}
}

// Diatonic positions count letter names, independent of accidentals.
function staffPitch(label){
 return 7*Number(label.at(-1))+'CDEFGAB'.indexOf(label[0])
}
function chordNameAt(task,m){
 const d=(m-task.root+60)%12
 const steps={0:0,2:1,3:2,4:2,7:4,9:5,10:6,11:6}[d]
 const i=('CDEFGAB'.indexOf(task.rootName[0])+steps)%7
 const change=(m-[0,2,4,5,7,9,11][i]+18)%12-6
 return 'CDEFGAB'[i]+(change<0?'♭':'♯').repeat(Math.abs(change))+(Math.floor((m-change)/12)-1)
}
function toneStaff(task,voice){
 const chord=task.root!==undefined,target=task.sung||nameOf(task.target)
 const root=chord?task.back.find(m=>m%12===task.root%12)??task.target:task.back[0]
 const ref=chord?chordNameAt(task,root):task.reference||nameOf(root)
 const backing=chord?task.back.map(m=>chordNameAt(task,m)):[]
 const ink='#302760',green='#00695e',grey='#69718e'
 const clef=voice==='Bass'?'bass':voice==='Tenor'?'tenor':'treble'
 const bottom=chord?30:({bass:18,tenor:23,treble:30})[clef]
 const y=n=>40-5*(staffPitch(n)-bottom)
 const ys=[ref,target,...backing].map(y)
 const top=Math.min(-21,Math.min(...ys)-12),low=Math.max(chord?110:clef==='tenor'?74:60,Math.max(...ys)+12)
 const path=(d,c=ink,w=1)=>'<path d="'+d+'" stroke="'+c+'" fill="none" stroke-width="'+w+'" stroke-linecap="round"/>'
 const text=(x,b,t,c,size=13)=>'<text x="'+x+'" y="'+b+'" fill="'+c+'" text-anchor="middle" font-weight="600" font-size="'+size+'">'+t+'</text>'
 const label=(chord?'Root ':'Reference ')+ref+(chord?', backing '+backing.join(', '):'')+', sing '+target
 let s='<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 '+top+' 330 '+(low-top+24)+'" role="img" aria-label="'+label+'" style="font-family:system-ui,sans-serif">'
 function stave(type,offset){
  s+='<g transform="translate(0 '+offset+')">'
  for(let i=0;i<5;i++)s+=path('M9 '+i*10+'H321','#9b9fb7')
  s+='<g transform="translate(13 0)">'
  if(type==='bass'){
   s+='<path fill="'+ink+'" d="M5 10C5 -2 27 -6 27 10C27 24 11 31 2 35C15 26 22 17 20 7C19 -1 8 1 7 8A4 4 0 1 1 5 10"/><circle cx="33" cy="5" r="2"/><circle cx="33" cy="15" r="2"/>'
  }else{
   s+=path('M14 35C4 29 14 15 24 21C37 31 20 48 7 37C-9 22 33 4 17 -16C4 -4 23 30 21 47Q19 60 10 51',ink,2.4)
   s+='<circle cx="12" cy="50" r="3.5" fill="'+ink+'"/>'
   if(type==='tenor')s+=text(17,68,'8',ink,12)
  }
  s+='</g></g>'
 }
 stave(chord?'treble':clef,0)
 if(chord){stave('bass',60);s+=path('M9 0V100',grey,1.5)}
 function note(n,x,color,shift=0,acc=0){
  const b=y(n),base=chord&&b>50?60:0
  for(let z=base+50;z<=b;z+=10)s+=path('M'+(x+shift-12)+' '+z+'h24',ink,1.35)
  for(let z=base-10;z>=b;z-=10)s+=path('M'+(x+shift-12)+' '+z+'h24',ink,1.35)
  const sign=n.slice(1,-1)
  if(sign)s+=text(x-17-acc,b+6,sign,color,18)
  s+='<g transform="translate('+(x+shift)+' '+b+')" fill="'+color+'"><ellipse rx="8" ry="5.3"/><ellipse rx="3.7" ry="4.3" transform="rotate(-27)" fill="#faf9ff"/></g>'
 }
 const left=chord?91:110,right=chord?269:248
 note(ref,left,ink)
 s+=text(left,low+13,(chord?'Root ':task.reference?'Root ':'Hear ')+ref,ink)
 if(chord){
  let last=-Infinity,previousShift=0
  backing.forEach((n,i)=>{
   const step=staffPitch(n)
   const shift=step-last===1&&!previousShift?15:0
   note(n,180,grey,shift,i*11)
   last=step;previousShift=shift
  })
  s+=text(180,low+13,'Backing',grey)
 }
 note(target,right,green)
 s+=text(right,low+13,'Sing '+target,green)
 return s+'</svg>'
}
