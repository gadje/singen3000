// Original major-key phrases. Digits are scale degrees, with 8 the upper tonic.
// A short anacrusis, arch or turn leads to a cadence, never a random walk.
const phrases=[
 ['321','121','231','678','878','345','543',
  '1321','3421','3231','5321','4321','1235','5678','8678',
  '12321','34531','54321','13531','32321','53231','56768','87678',
  '134321','353421','123531','343231','565678','531231',
  '1234321','1354321','3212321','3456531','8765678','5345321',
  '13234321','12354321','34532321','56534531','87675678',
  '123454321','135654321','343212321','56765678'],
 ['154','512','413','587','254',
  '5121','4121','5431','1545','1432','5878','2543',
  '15431','14321','51231','12543','25431','58768','54121',
  '154321','145321','512321','125431','254321','587678',
  '1545321','1432321','5123421','1254321','3451321',
  '15432321','51234321','13454321','12565431','15876578'],
 ['165','612','276','387','723',
  '1653','6121','2787','3878','7231','1654',
  '16531','61231','38768','27878','16545',
  '165431','612321','387678','165321','276578','723421',
  '1654321','6123421','3878678','1654531','2787678',
  '16543231','61234321','38765678','16565431','27875678']
]
// Approach figures end a step away from the answering phrase.
const figures=['12','32','53','65','23','76','123','343','565','321','543','678','876','132','345','1234','3454','5432','5676','8765','3234','5654','3212']
const keys={
 Bass:[['G',43],['A',45],['F',41]],
 Tenor:[['F',53],['G',55],['D',50]],
 Alto:[['C',60],['A',57],['G',55]],
 Soprano:[['D',62],['F',65],['C',60]]
}
const scale=[0,2,4,5,7,9,11,12]
const keyNames={C:'C D E F G A B C',D:'D E F♯ G A B C♯ D',F:'F G A B♭ C D E F',G:'G A B C D E F♯ G',A:'A B C♯ D E F♯ G♯ A'}
function melodyName(key,tonic,d){
 return keyNames[key].split(' ')[d-1]+(Math.floor((tonic+scale[d-1])/12)-1)
}
function phraseFor(notes,level,tonic,range,prior){
 const len=notes.length,pool=[]
 const ends=phrases[level].filter(s=>s.length<=len&&s.length!==len-1)
 for(let trial=0;trial<100;trial++){
  let line=pick(ends)
  while(line.length<len){
   const gap=len-line.length
   const choices=figures.filter(f=>f.length<=gap&&gap-f.length!==1&&Math.abs(+f.at(-1)-line[0])===1)
   if(!choices.length)break
   line=pick(choices)+line
  }
  if(line.length!==len||line===prior)continue
  if(/(\d\d)\1\d/.test(line))continue
  let cost=0,large=0,turns=0
  for(let i=0;i<len;i++){
   const d=+line[i],jump=d-line[i-1],size=Math.abs(jump),m=tonic+scale[d-1]
   if(m<range[0]||m>range[1]){cost=Infinity;break}
   if(!i)continue
   if(size> [2,4,5][level]||size===0||Math.abs(scale[d-1]-scale[line[i-1]-1])===6){cost=Infinity;break}
   if(size>=3){
    large=Math.max(large,size)
    if(i+1===len||+line[i+1]-d!==-Math.sign(jump)){cost=Infinity;break}
    if(notes[i-1].d<6||notes[i].d<6)cost+=6

   }else if(size===2&&notes[i].d<6)cost+=2
   if(i>1&&jump*(line[i-1]-line[i-2])<0)turns++
   if(m===range[0]||m===range[1])cost+=1
  }
  if(level>0&&large<(level===2?5:3))continue
  if(![1,8].includes(+line.at(-1)))cost+=2
  cost+=Math.max(0,turns-Math.ceil(len/3))*1.6
  if(len>=6&&new Set(line).size<4)cost+=4
  if(len>5&&line.indexOf(Math.max(...line))===line.lastIndexOf(Math.max(...line)))cost-=1
  if(Number.isFinite(cost))pool.push({line,cost})
 }
 if(!pool.length)return null
 const min=Math.min(...pool.map(o=>o.cost))
 return pick([...new Set(pool.filter(o=>o.cost<=min+2).map(o=>o.line))])
}
function makeMelody(metre,count,level,rhythm,voice,key,previous){
 const tonic=keys[voice].find(k=>k[0]===key)[1]
 for(let attempt=0;attempt<120;attempt++){
  const bars=Array.from({length:count},()=>makeBar(metre,rhythm))
  // Space for a breath, but no arbitrary holes in the middle of a fast run.
  if(Math.random()<.32){
   const b=bars[0],choices=b.notes.filter((n,i)=>i===b.notes.length-1||i===0&&rhythm>0)
   if(b.notes.length>3&&!b.notes.some(n=>n.rest)&&choices.every(n=>n.d>=6))pick(choices).rest=true
  }
  const notes=bars.flatMap(b=>b.notes.filter(n=>!n.rest))
  if(notes.length<3||notes.length>16||bars.some(b=>!b.notes.some(n=>!n.rest)))continue
  if(attempt<25&&(notes.at(-1).d<6||notes.length<Math.min(4,groups[metre].length+1)))continue
  const phrase=phraseFor(notes,level,tonic,ranges[voice],previous?.[0].phrase)
  if(!phrase)continue
  if(attempt<45&&notes.some((n,i)=>i&&Math.abs(phrase[i]-phrase[i-1])>=3&&(n.d<6||notes[i-1].d<6)))continue
  bars.forEach(b=>Object.assign(b,{phrase,voice,key,tonic}))
  notes.forEach((n,i)=>{
   n.degree=+phrase[i];n.m=tonic+scale[n.degree-1];n.label=melodyName(key,tonic,n.degree)
  })
  return bars
 }
 throw Error('Could not fit a phrase')
}
function melodyStaff(bars){
 const bar=staffPhrase(bars)
 const bass=bar.voice==='Bass',tenor=bar.voice==='Tenor'
 const bottom=bass?18:tenor?23:30,ink='#2e285c'
 const pitch=n=>n.rest?72:92-5*(staffPitch(n.label)-bottom)
 const sig={C:[],F:[4],G:[8],D:[8,5],A:[8,5,9]}[bar.key]
 const left=87+sig.length*11,width=left+20+staffSpan(bar,bars.length,245)
 const x=t=>left+(width-left-20)*t/bar.total
 const line=(x,y,b,c,w=1,color=ink)=>'<path d="M'+x+' '+y+' L'+b+' '+c+'" stroke="'+color+'" stroke-width="'+w+'"/>'
 const text=(x,y,t,size=13)=>'<text x="'+x+'" y="'+y+'" text-anchor="middle" fill="'+ink+'" font-size="'+size+'" font-weight="bold">'+t+'</text>'
 const description=bar.notes.map(n=>n.rest?'rest':n.label).join(', ')
 let s='<svg viewBox="0 0 '+width+' 154" data-left="'+left+'" data-right="'+(width-20)+'" role="img" aria-label="'+(bars.length===2?'Bars 1 and 2':'Bar 1')+', '+bar.key+' major, '+description+'" xmlns="http://www.w3.org/2000/svg">'
 for(let i=0;i<5;i++)s+=line(5,52+i*10,width-5,52+i*10,1,'#9b9fb0')
 s+=line(5,52,5,92)+line(width-5,52,width-5,92,2)
 s+='<g transform="translate(9 52)">'
 if(bass)s+='<path fill="'+ink+'" d="M5 10C5 -2 27 -6 27 10C27 24 11 31 2 35C15 26 22 17 20 7C19 -1 8 1 7 8A4 4 0 1 1 5 10"/><circle cx="33" cy="5" r="2"/><circle cx="33" cy="15" r="2"/>'
 else{
  s+='<path fill="none" stroke="'+ink+'" stroke-width="2.4" d="M14 35C4 29 14 15 24 21C37 31 20 48 7 37C-9 22 33 4 17 -16C4 -4 23 30 21 47Q19 60 10 51"/><circle cx="12" cy="50" r="3.5" fill="'+ink+'"/>'
  if(tenor)s+=text(17,68,'8',12)
 }
 s+='</g>'
 sig.forEach((v,i)=>s+=text(49+11*i,98-5*v+(bass?10:0),bar.key==='F'?'♭':'♯',20))
 const [num,den]=bar.metre.split('/')
 s+=text(left-23,69,num,20)+text(left-23,89,den,20)
 if(bars.length===2)s+='<g class="barline">'+line(x(bars[0].total)-13,52,x(bars[0].total)-13,92,1.35)+'</g>'
 const flags=n=>!n||n.rest?0:n.d===3?2:n.d<=6?1:0
 bar.notes.forEach((n,i)=>{
  const a=x(n.at),y=pitch(n)
  if(n.rest){s+='<g transform="translate(0 15)">'+restSymbol(a,n.d,ink)+'</g>';return}
  const group=bar.notes.filter(k=>k.group===n.group&&flags(k))
  const down=(flags(n)?group.reduce((v,k)=>v+pitch(k),0)/group.length:y)<72
  const side=down?-1:1,b=a+side*5.5
  const beam=(flags(n)?(down?Math.max:Math.min)(...group.map(pitch)):y)-side*31
  const prev=bar.notes[i-1],next=bar.notes[i+1]
  const before=prev?.group===n.group?flags(prev):0,after=next?.group===n.group?flags(next):0
  for(let z=102;z<=y;z+=10)s+=line(a-10,z,a+10,z,1.3)
  for(let z=42;z>=y;z-=10)s+=line(a-10,z,a+10,z,1.3)
  s+='<g data-hit="'+i+'"><ellipse cx="'+a+'" cy="'+y+'" rx="'+(n.d===48?8:6.3)+'" ry="4.65" transform="rotate(-17 '+a+' '+y+')" fill="'+ink+'"/>'
  if(n.d>=24)s+='<ellipse cx="'+a+'" cy="'+y+'" rx="3.7" ry="2.4" fill="white" transform="rotate(-20 '+a+' '+y+')"/>'
  if(n.d!==48)s+=line(b,y,b,beam,1.5)
  if(n.d===18||n.d===36)s+='<circle cx="'+(a+11)+'" cy="'+(y%10===2?y-5:y)+'" r="2" fill="'+ink+'"/>'
  for(let j=1;j<=flags(n);j++){
   const h=beam+side*(j-1)*7
   if(after>=j)s+=line(b-.6,h,x(next.at)+side*5.5+.6,h,4)
   else if(before<j){
    if(j===2&&(before||after))s+=line(b,h,b+(after?8:-8),h,4)
    else s+='<path transform="translate('+b+' '+h+') scale(1 '+side+')" d="M0 -1q14 9 8 19q2 -9 -8 -13" fill="'+ink+'"/>'
   }
  }
  if(n.d===4&&!before)s+=text(x(n.at+4)+side*5.5,beam+(down?17:-7),'3',14)
  s+='</g>'
 })
 return s+'<line class="cursor" x1="0" x2="0" y1="10" y2="128" stroke="#008877" stroke-width="2" visibility="hidden"/></svg>'
}
