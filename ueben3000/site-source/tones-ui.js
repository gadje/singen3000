const el=id=>document.getElementById(id),tabs=[...document.querySelectorAll('nav button')]
const options=(id,items)=>el(id).replaceChildren(...items.map(([v,label])=>new Option(label,v)))
const menu=(id,list)=>options(id,list.map(x=>[x,x]))
options('voice',Object.entries(ranges).map(([v,[lo,hi]])=>[v,v+' · '+nameOf(lo)+'–'+nameOf(hi)]))
menu('interval',Object.keys(intervals));el('interval').value='Perfect fifth'
menu('direction',['Above','Below']);menu('quality',['Major','Minor','Dominant 7'])
function setRoles(){
 const previous=el('role').value,list=chordParts(el('quality').value)
 menu('role',list)
 el('role').value=list.includes(previous)?previous:['Eleventh','♯11'].includes(previous)?list[parts.length]:'Third'
}
setRoles()
el('role').value='Third'
let level=0,task,ctx,stream,analyser,data,detect,token=0,running=false,points=[],nodes=[],raf
const saved=key=>{try{return localStorage.getItem('tones-'+key)}catch{}}
const save=(key,value)=>{try{localStorage.setItem('tones-'+key,value)}catch{}}
if(Object.hasOwn(ranges,saved('voice')))el('voice').value=saved('voice')
el('speaker').checked=saved('speaker')==='yes'
const sustained=()=>level===2?el('sustainChord').checked:level===1&&el('sustain').checked
function setRange(){
 const [lo,hi]=ranges[el('voice').value]
 options('note',Array.from({length:hi-lo+1},(_,i)=>[lo+i,nameOf(lo+i)]))
 el('note').value=String(({Bass:48,Tenor:55,Alto:60,Soprano:67})[el('voice').value])
 save('voice',el('voice').value)
}
function update(){
 tabs.forEach((b,i)=>b.setAttribute('aria-pressed',String(level===i)))
 const unison=el('interval').value==='Unison'
 for(const [id,show] of Object.entries({sustainChord:level===2,sustain:level===1,interval:level===1,direction:level===1&&!unison,quality:level===2,role:level===2,guide:level===2||level===1&&!unison}))el(id).parentElement.hidden=!show
 task=exercise(level,+el('note').value,el('interval').value,el('direction').value,el('quality').value,el('role').value)
 el('notation').innerHTML=toneStaff(task,el('voice').value)
 el('context').textContent=['Foundation','Next steps','Further practice'][level]
 el('title').textContent=task.title;el('pitch').textContent=task.sung||nameOf(task.target)
 for(const opt of el('note').options||[])opt.textContent=+opt.value===task.target?el('pitch').textContent:nameOf(+opt.value)
 el('prompt').textContent=task.prompt
 const speaker=el('speaker').checked
 const help=level===1
  ?sustained()?'The root keeps playing while you sing.'+(speaker?' Keep the volume low. For unison, headphones help the mic distinguish your voice.':'')
   :'Listen to the root, then hold your interval after it fades.'
  :level===2
  ?sustained()?'The backing chord keeps playing while you sing.'+(speaker?' Keep the volume low so the mic can pick out your voice.':'')
   :'Listen to the chord, then sing your note after it fades.'
  :speaker?'Listen first, then sing in the quiet so the mic only hears you.':'Wear headphones to sing with the backing.'
 el('help').textContent=help+' Auto next gives you three seconds to breathe.'
 points=[];el('reading').textContent='Ready';el('status').textContent='Take a breath';el('error').textContent='';draw()
}
const canvas=el('graph'),g=canvas.getContext('2d')
function draw(progress=1){
 const w=canvas.clientWidth,h=canvas.clientHeight,d=Math.min(devicePixelRatio||1,2)
 if(canvas.width!==Math.round(w*d)||canvas.height!==Math.round(h*d)){canvas.width=Math.round(w*d);canvas.height=Math.round(h*d)}
 g.setTransform(d,0,0,d,0,0);g.clearRect(0,0,w,h)
 const y=v=>h/2-Math.max(-1,Math.min(1,v))*(h/2-9),x=t=>52+(w-58)*t
 g.fillStyle='#77e8ca26';g.fillRect(50,y(.25),w-50,y(-.25)-y(.25))
 g.font='12px system-ui';g.textBaseline='middle'
 for(const [n,label] of [[1,'Sharp'],[0,'In tune'],[-1,'Flat']]){
  g.fillStyle=n?'#e1deee':'#a6efdb';g.fillText(label,0,y(n))
  g.fillStyle=n?'#ffffff30':'#a6efdb90';g.fillRect(50,y(n),w-50,1)
 }
 for(const [t,v] of points){
  g.fillStyle=Math.abs(v)<=.25?'#83efcd':'#ffa6c8'
  g.beginPath();g.arc(x(t),y(v),2.6,0,2*Math.PI);g.fill()
 }
 if(progress<1){g.fillStyle='#fff9';g.fillRect(x(progress),0,1,h)}
}
function silence(){
 for(const [o,a] of nodes){
  const t=ctx.currentTime
  a.gain.cancelScheduledValues(t);a.gain.setTargetAtTime(0,t,.012)
  try{o.stop(t+.06)}catch{}
 }
 nodes=[]
}
function stop(){
 token++;cancelAnimationFrame(raf);silence()
 stream?.getTracks().forEach(t=>t.stop());stream=null;analyser?.disconnect();analyser=null
 running=false;el('start').textContent='Start singing';el('status').textContent='Mic off'
}
function play(notes,at,len,volume=.16){
 for(const m of notes){
  const freq=440*2**((m-69)/12)
  for(const [harmonic,weight] of [[1,1],[2,.26],[3,.12],[4,.035]]){
   const o=ctx.createOscillator(),a=ctx.createGain(),v=weight*volume/Math.sqrt(notes.length)
   o.frequency.value=freq*harmonic
   a.gain.setValueAtTime(0,at);a.gain.linearRampToValueAtTime(v,at+.08)
   a.gain.exponentialRampToValueAtTime(v*.76,at+.48)
   a.gain.setValueAtTime(v*.76,at+len-.22);a.gain.linearRampToValueAtTime(0,at+len)
   o.connect(a);a.connect(ctx.destination);o.start(at);o.stop(at+len+.02)
   nodes.push([o,a]);o.onended=()=>{o.disconnect();a.disconnect()}
  }
 }
}
function next(){
 const [lo,hi]=ranges[el('voice').value]
 const choices=Array.from({length:hi-lo+1},(_,i)=>lo+i).filter(n=>n!==task.target&&Math.abs(n-task.target)<=7)
 el('note').value=String(choices[Math.floor(Math.random()*choices.length)])
 update()
}
function round(id){
 silence()
 const duration=+el('duration').value,speaker=el('speaker').checked,at=ctx.currentTime+.07
 const begin=at+(speaker?3:2),end=begin+duration
 const holdBacking=level===0?!speaker:sustained()
 const cueLength=speaker?2.45:1.6
 const removeBacking=speaker&&sustained()&&!task.back.includes(task.target)
 const filter=removeBacking?speakerReader(ctx.sampleRate,data.length,detect):null
 const backing=new Set(task.back)
 play(task.back,at,holdBacking?end-at:cueLength,speaker&&holdBacking?.075:.16)
 if(!el('guide').parentElement.hidden&&el('guide').checked)play([task.target],at,speaker?2.45:duration+2,.036)
 points=[];let recent=[],last=-1,finished=false,steady=0,previousGood=false
 el('reading').textContent='Listen';el('status').textContent=holdBacking?'Join in when ready':'Sing after the sound fades'
 function tick(){
  if(id!==token)return
  const now=ctx.currentTime,t=now-begin
  if(now>=end){
   if(!finished){
    finished=true
    const values=points.map(p=>p[1]),mid=medianNote(values)
    el('reading').textContent=mid===null?'No clear pitch':format(mid)
    el('status').textContent=mid===null?'Try a little closer to the mic':steady.toFixed(1)+' s in tune'
    draw()
   }
   if(!el('auto').checked){const result=el('status').textContent;stop();el('status').textContent=result;return}
   el('status').textContent='Breathe · '+Math.ceil(Math.max(0,end+3-now))+' s'
   if(now>=end+3){next();round(id);return}
  }else if(t>=0&&t-last>=.04){
   const elapsed=t-last;last=t;analyser.getFloatTimeDomainData(data)
   const f=filter?filter(data,backing,task.target):detect(data,task.target)
   recent.push(f.m);if(recent.length>5)recent.shift()
   const valid=recent.filter(m=>m!==null)
   if(valid.length>=3&&f.m!==null){
    const delta=medianNote(valid)-task.target
    if(previousGood&&Math.abs(delta)<=.25&&elapsed<.15)steady+=elapsed
    previousGood=Math.abs(delta)<=.25
    points.push([t/duration,delta]);el('reading').textContent=format(delta)
   }else{previousGood=false;el('reading').textContent='Listening…'}
   el('status').textContent='Sing · '+Math.ceil(end-now)+' s';draw(t/duration)
  }
  raf=requestAnimationFrame(tick)
 }
 tick()
}
function format(v){return Math.abs(v)<=.25?'In tune':Math.abs(v).toFixed(2)+' st '+(v<0?'flat':'sharp')}
async function start(kind){
 stop();const id=token
 if(kind==='sing'){points=[];draw();el('reading').textContent='Ready'}
 el('error').textContent=''
 try{
  running=kind==='sing'
  if(running){el('start').textContent='Stop';el('status').textContent='Connecting mic…'}
  if(navigator.audioSession)try{navigator.audioSession.type=running?'play-and-record':'playback'}catch{}
  ctx??=new (window.AudioContext||window.webkitAudioContext)()
  await ctx.resume()
  if(id!==token)return
  if(!running){
   play(kind==='hint'?[task.target]:task.back,ctx.currentTime+.05,2.5)
   el('status').textContent=kind==='hint'?'Your note':'Backing'
   setTimeout(()=>{if(id===token)el('status').textContent='Ready'},2600);return
  }
  const input=await navigator.mediaDevices.getUserMedia({audio:{autoGainControl:false,noiseSuppression:false,echoCancellation:el('speaker').checked&&sustained()}})
  if(id!==token){input.getTracks().forEach(t=>t.stop());return}
  stream=input;input.getAudioTracks()[0].onended=()=>{if(token===id)stop()}
  await ctx.resume();if(id!==token)return
  analyser=ctx.createAnalyser();analyser.fftSize=2**Math.ceil(Math.log2(ctx.sampleRate*.042))
  ctx.createMediaStreamSource(stream).connect(analyser)
  data=new Float32Array(analyser.fftSize);detect=pitchReader(ctx.sampleRate,data.length)
  if(window.matchMedia?.('(max-width:900px),(pointer:coarse)')?.matches)document.querySelector?.('.panel')?.scrollIntoView?.({block:'start'})
  round(id)
 }catch(e){
  if(id!==token)return
  stop();el('error').textContent=e.name==='NotAllowedError'?'Allow microphone access to see your tuning. You can still listen to the notes.':'Could not start audio. Check your microphone and try again.'
 }
}
tabs.forEach((b,i)=>b.onclick=()=>{stop();level=i;update()})
for(const id of ['voice','note','interval','direction','quality','role','speaker','sustain','sustainChord','guide','duration'])el(id).onchange=()=>{
 stop();if(id==='voice')setRange()
 if(id==='quality')setRoles()
 save('speaker',el('speaker').checked?'yes':'no');update()
}
el('start').onclick=()=>running?stop():start('sing')
el('next').onclick=()=>{const resume=running;stop();next();if(resume)start('sing')}
el('listen').onclick=()=>start('back');el('hint').onclick=()=>start('hint')
window.addEventListener('pagehide',stop);window.addEventListener('resize',()=>draw())
document.addEventListener('visibilitychange',()=>{if(document.hidden)stop()})
setRange();update()
