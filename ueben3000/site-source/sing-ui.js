var coach=(()=>{
 const panel=$('sing'),part=$('singVoice'),split=$('singSplit'),go=$('singGo'),hint=$('singHint')
 const cv=$('singPlot'),g=cv.getContext('2d'),status=$('singState'),log=$('singLog'),rows=$('takes')
 const lineName=m=>['C','C♯','D','E♭','E','F','F♯','G','A♭','A','B♭','B'][m%12]+(Math.floor(m/12)-1)
 const pitchTolerance=()=>+$('pitchLimit').value,beatTolerance=()=>+$('timeLimit').value
 const pitchText=c=>c===null?'No pitch':Math.abs(c)<=pitchTolerance()?'In tune':Math.abs(c)+' st '+(c<0?'flat':'sharp')
 const beatText=t=>t===null?'—':Math.abs(t)<=beatTolerance()?'On time':Math.abs(t)+(Math.abs(t)===1?' beat ':' beats ')+(t<0?'early':'late')
 const grade=(n,l)=>n===null?'':Math.abs(n)<=l?'good':'bad'
 const display=(id,text,color='')=>{const el=$(id);if(el.textContent!==text)el.textContent=text;if(el.dataset.grade!==color)el.dataset.grade=color}
 let cue=null,pass=1,tempo=60
 function showPass(){
  $('passInfo').hidden=!repeat||!on
  if(on&&repeat)$('passInfo').textContent='Loop · Bars '+first+'–'+lastBar+' · Pass '+pass
 }
 function nextPass(){
  if(!on)return
  pass++
  showPass()
 }
 let speakers=false,filterSpeaker,backing,trace
 const defaultHint=hint.textContent
 function route(useSpeakers){
  if(on)return
  speakers=useSpeakers
  $('headphones').setAttribute('aria-pressed',String(!speakers))
  $('speakers').setAttribute('aria-pressed',String(speakers))
  $('speakerHelp').hidden=!speakers
  $('guideLabel').hidden=speakers
  hint.textContent=speakers?'Opening chord, your note, then one bar of clicks. Your mic stays on this device. No recordings are saved.':defaultHint
 }
 $('headphones').onclick=()=>route(false)
 $('speakers').onclick=()=>route(true)
 let layout,line=[],frames=[],history=[],on=false,stream,source,analyser,data,detector,voice=0
 let origin=0,cursor=0,speed=1,lastClock=-1,previous=-99,clicks=false,snapshot=[],inputDelay=0,lastDraw=0,lastEntry=-99
 voices.forEach((v,i)=>part.add(new Option(v,i)))
 function select(){
  voice=+part.value
  $('divisi').hidden=!music.some(e=>e[2]===voice&&e[3].length>1)
  line=singLine(music,voice,split.selectedIndex===0,seconds)
  layout=pitchLayout(line)
  cv.style.height=layout.height+'px'
  history=[];frames=[];log.hidden=true;$('singLive').hidden=true
 }
 select()
 part.onchange=split.onchange=select
 $('guideVoice').onchange=()=>mix()
 let chosen=-1,groups=[]
 const revisit=n=>n?' · '+n+' to revisit':''
 const stateNames={good:'Sounding good',work:'Try another run',mixed:'A few notes to revisit',partial:'Sounding good so far',empty:'No notes yet'}
 function inspect(i){
  chosen=i
  const z=groups[i]
  for(const [j,btn] of Array.from($('zoneMap').children||[]).entries())btn.setAttribute('aria-pressed',String(j===i))
  const title=z.from===z.to?'Bar '+z.from:'Bars '+z.from+'–'+z.to
  $('zoneName').textContent=title+' · '+stateNames[z.state]
  $('zoneCount').textContent=z.notes.length?z.tested+' of '+z.notes.length+(z.notes.length===1?' note':' notes')+' reviewed'+revisit(z.bad):'Your part rests here.'
  const clef=/bass|baritone|lows/i.test(voices[voice])?'bass':/tenor/i.test(voices[voice])?'tenor':'treble'
  const per=Math.max(2,Math.min(12,Math.floor((rows.clientWidth-62)/88)))
  rows.replaceChildren()
  for(let k=0;k<z.notes.length;k+=per){
   const wrap=document.createElement('div'),chunk=z.notes.slice(k,k+per)
   wrap.className='staffLine'
   wrap.innerHTML=reviewStaff(chunk,clef,pitchTolerance(),beatTolerance(),lineName)
   const seekNote=e=>{
    const ref=e.target.closest('[data-index]')
    if(!ref)return
    if(running||starting)pauseAudio()
    const n=chunk[+ref.dataset.index]
    navigate(Math.max(n.s>=lo()&&n.s<hi()?lo():0,n.s-.95*rate))
    hint.textContent='Ready for bar '+n.bar+'. Tap Start singing to retry.'
    go.scrollIntoView({block:'center'})
   }
   wrap.onclick=seekNote
   wrap.onkeydown=e=>{if(e.key==='Enter'||e.key===' '){e.preventDefault();seekNote(e)}}
   rows.append(wrap)
  }
  $('retryZone').disabled=!line.some(n=>n.e>secs[z.from-1]+.001&&n.s<secs[z.to]-.001)

 }
 function review(){
  log.hidden=on||!history.length
  if(!history.length)return
  groups=reviewZones(line,history,bar,count,pitchTolerance(),beatTolerance())
  const bad=groups.reduce((a,z)=>a+z.bad,0),tested=groups.reduce((a,z)=>a+z.tested,0)
  $('singSummary').textContent=tested+(tested===1?' note reviewed':' notes reviewed')+revisit(bad)
  if(!log.open)return
  const map=$('zoneMap')
  map.replaceChildren()
  groups.forEach((z,i)=>{
   const btn=document.createElement('button')
   btn.dataset.state=z.state
   btn.textContent=z.from===z.to?String(z.from):z.from+'–'+z.to
   btn.title='Bars '+btn.textContent+' · '+stateNames[z.state]
   btn.setAttribute('aria-label',btn.title);btn.onclick=()=>inspect(i)
   map.append(btn)
  })
  if(chosen<0){
   const last=Math.floor(bar(history.at(-1).s)/4)
   chosen=groups[last].bad?last:groups.reduce((best,z,i)=>z.bad>groups[best].bad?i:best,last)
  }
  inspect(chosen)
 }
 $('retryZone').onclick=()=>{
  const zone=groups[chosen]
  if(!zone)return
  return beginSinging(zone)
 }
 log.ontoggle=()=>{if(log.open)review()}
 for(const id of ['pitchLimit','timeLimit'])$(id).onchange=review
 $('clearTake').onclick=()=>{history=[];chosen=-1;review()}
 function finish(t,force=false){
  if(!frames.length)return
  let changed=false
  while(cursor<line.length){
   const n=line[cursor]
   if(n.e>t+.001&&(!force||t-n.s<Math.min(n.e-n.s,.25*speed)))break
   if(n.s>=t)break
   if(Math.min(n.e,t)-Math.max(origin,n.s)>.09*speed){
    const res=assessNote(line,cursor,frames,speed,origin,t,tempo)
    history.push({...n,...res});if(history.length>1500)history.shift()
    changed=true
   }
   cursor++
  }
  if(changed&&log.open)review()
 }
 function reset(s){
  trace=speakerTrace()
  origin=s;speed=rate;tempo=Number($('speed').value);frames=[];lastClock=-1;previous=-99;lastEntry=-99
  cursor=line.findIndex(n=>n.e>s+.001);if(cursor<0)cursor=line.length
  display('singBeat','—')
 }
 function plot(t){
  const width=Math.max(220,cv.clientWidth),scale=Math.min(2,window.devicePixelRatio||1)
  const {height,step,y,low,high}=layout
  if(cv.width!==Math.round(width*scale)||cv.height!==height*scale){cv.width=Math.round(width*scale);cv.height=Math.round(height*scale)}
  g.setTransform(scale,0,0,scale,0,0);g.clearRect(0,0,width,height)
  const span=width<500?4:6,left=t-span*.6*speed,right=t+span*.4*speed,x=s=>(s-left)*width/(right-left)
  const notes=line.filter(n=>n.e>=left&&n.s<=right)
  g.fillStyle='#ffffff0b'
  for(let m=low;m<=high;m++)g.fillRect(0,y(m),width,1)
  g.font='11px system-ui';g.fillStyle='#c9d0eb'
  for(let i=0;i<secs.length-1;i++)if(secs[i]>=left&&secs[i]<right){
   const a=x(secs[i]);g.fillStyle='#ffffff25';g.fillRect(a,0,1,height);g.fillStyle='#ccd2ec';g.fillText(String(i+1),a+4,13)
  }
  for(const n of notes){
   const h=Math.max(2,pitchTolerance()*step)
   g.fillStyle='#b9a6ff75';g.fillRect(x(n.s),y(n.m)-h,Math.max(2,x(n.e)-x(n.s)-2),2*h)
   g.fillStyle='#e3dbff';g.fillRect(x(n.s),y(n.m)-1,Math.max(2,x(n.e)-x(n.s)-2),2)
  }
  let edgeAt=-Infinity
  for(const f of frames)if(f.t>=left&&f.m!==null){
   g.fillStyle=f.target===null?'#acafc9':Math.abs(f.m-f.target)<=pitchTolerance()?'#67ead2':'#ff91b5'
   const py=y(f.m),px=x(f.t)
   if(py<4||py>height-4){
    if(f.target!==null&&px-edgeAt>66){
     g.fillText((py<4?'↑ ':'↓ ')+Math.abs(f.m-f.target).toFixed(1)+' st',px,py<4?25:height-8)
     edgeAt=px
    }
    continue
   }
   g.beginPath();g.arc(px,py,2.4,0,2*Math.PI);g.fill()
  }
  g.fillStyle='#fff9';g.fillRect(x(t),0,1.5,height)
 }
 function tick(){
  if(!on||!running||!analyser||ctx.currentTime-lastClock<.023)return
  lastClock=ctx.currentTime
  const latency=Math.max(0,inputDelay+(ctx.outputLatency||0)+(ctx.baseLatency||0)+data.length/ctx.sampleRate/2+Math.min(800,Math.max(-250,+$('singDelay').value||0))/1000)
  const t=now()-latency*rate
  if(cue){
   const audible=ctx.currentTime-(ctx.outputLatency||0)-(ctx.baseLatency||0)
   if(audible<cue.end){
    const stage=cue.stages.filter(x=>x.at<=audible).at(-1)
    display('singNote',stage?.note!==undefined?lineName(stage.note):stage?.text||'Ready')
    display('singPitch',stage?.note!==undefined?'Your note':stage?.text?.includes('/')?'Count in':'Listen')
    plot(origin)
    if(t<origin-.32*rate)return
   }else cue=null
  }
  if(t<previous-.03){finish(previous,true);reset(pos)}
  previous=t
  analyser.getFloatTimeDomainData(data)
  finish(t)
  const n=line[cursor],activeNote=n&&t>=n.s&&t<n.e?n:null
  const target=activeNote?.m??null
  const f=speakers?trace(filterSpeaker(data,backing(t,speed,voice,tracks),target),t/speed,target):detector(data)
  frames.push({t,...f,target,speaker:speakers})
  while(frames.length&&frames[0].t<Math.min(t-5*speed,(n?.s??t)-.7*speed))frames.shift()
  if(cue)return
  display('singNote',activeNote?lineName(n.m):t<origin?'Ready':'Rest')
  const m=activeNote?medianNote(frames.slice(-5).filter(z=>z.t>=n.s&&z.m!==null).map(z=>z.m)):null
  const c=m===null?null:Math.round((m-n.m)*100)/100
  display('singPitch',activeNote?(c===null&&f.uncertain?'Unclear':pitchText(c)):'—',grade(c,pitchTolerance()))
  if(!activeNote&&t>=origin&&line[cursor-1]&&t-line[cursor-1].e>.8*speed)display('singBeat','—')
  if(activeNote&&lastEntry!==n.s&&t>=n.s+.07*speed){
   const {onset}=assessNote(line,cursor,frames,speed,origin,t,tempo)
   if(onset!==null||t>n.s+.42*speed){
    display('singBeat',beatText(onset),grade(onset,beatTolerance()));lastEntry=n.s
   }
  }else if(activeNote&&t<n.s+.07*speed)display('singBeat','…')
  if(lastClock-lastDraw>.032||lastClock<lastDraw){plot(t);lastDraw=lastClock}
 }
 function release(){
  if(!on)return
  if(previous>=origin)finish(previous,true)
  on=false;showPass()
  cue=null;filterSpeaker=backing=null
  if(stream)stream.getTracks().forEach(t=>t.stop())
  source?.disconnect();analyser?.disconnect();stream=source=analyser=null
  tracks.forEach((t,i)=>Object.assign(t,snapshot[i]));mix()
  go.textContent='Start singing';go.setAttribute('aria-pressed','false');$('noEcho').disabled=part.disabled=split.disabled=$('headphones').disabled=$('speakers').disabled=false
  status.textContent='Mic off';hint.textContent='Microphone off. Start singing to try again.'
  if(history.length){chosen=repeat?Math.floor((first-1)/4):-1;log.open=true;review()}
 }
 async function listen(id){
  if(!on)return true
  try{
   if(!navigator.mediaDevices?.getUserMedia)throw Error()
   const mic=await navigator.mediaDevices.getUserMedia({audio:{autoGainControl:false,echoCancellation:speakers&&!$('noEcho').checked,noiseSuppression:false,channelCount:1}})
   if(id!==attempt||!on){mic.getTracks().forEach(t=>t.stop());return false}
   stream=mic
   const track=stream.getAudioTracks()[0]
   track.onended=()=>{if(on&&stream===mic)pauseAudio('Microphone disconnected.')}
   inputDelay=Math.min(.35,track.getSettings?.().latency||0)
   if(ctx.state!=='running')await ctx.resume()
   if(id!==attempt||!on)return false
   source=ctx.createMediaStreamSource(stream);analyser=ctx.createAnalyser()
   analyser.fftSize=2**Math.ceil(Math.log2(.042*ctx.sampleRate))
   source.connect(analyser)
   data=new Float32Array(analyser.fftSize);detector=pitchReader(ctx.sampleRate,data.length)
   if(speakers){
    filterSpeaker=speakerReader(ctx.sampleRate,data.length,detector)
    backing=accompaniment(music,seconds)
   }
   status.textContent='Mic on · '+voices[voice]
   hint.textContent=(speakers&&track.getSettings?.().echoCancellation===false?'Device echo cancellation is off. ':'')+'Follow the lavender notes. Tap Stop singing to see how it sounded.'
   $('singLive').hidden=false;clicks=true
   if(window.matchMedia?.('(max-width:820px)')?.matches)go.scrollIntoView?.({block:'start'})
   reset(pos);return true
  }catch(e){
   if(id===attempt){
    pauseAudio()
    hint.textContent=e.name==='NotAllowedError'?'Allow microphone access in browser settings, then try again.':'Microphone unavailable. Open the live player in Safari or Chrome and check your input device.'
   }
   return false
  }
 }
 function startTime(time){
  if(!on||!analyser)return time
  reset(pos);showPass()
  if(!clicks&&!cue)return time
  clicks=false
  const k=bar(pos),length=secs[k+1]-secs[k]
  const pulses=pulsesInBar(length,k)
  const plan=rehearsalCues(music,seconds,line,pos,hi(),length,pulses)
  const exact=explicitBeats(k)
  if(exact)plan.pulseOffsets=exact.map(t=>t-secs[k])
  cue=playCues(plan,time,rate,(at,d,f,volume,click,down)=>{
   if(click)return woodClick(at,down,true)
   const o=ctx.createOscillator(),gain=ctx.createGain()
   o.frequency.value=f
   o.type='triangle'
   gain.gain.setValueAtTime(.0001,at)
   gain.gain.linearRampToValueAtTime(volume,at+.028)
   gain.gain.setValueAtTime(volume*.77,at+d-.19)
   gain.gain.exponentialRampToValueAtTime(.0001,at+d)
   o.connect(gain);gain.connect(master);o.start(at);o.stop(at+d+.01);active.add(o)
   o.onended=()=>{active.delete(o);o.disconnect();gain.disconnect()}
  })
  return cue.end
 }
 go.onclick=()=>on?pauseAudio():beginSinging()
 function beginSinging(zone){
  if(running||starting||on)pauseAudio()
  if(zone){
   first=zone.from;lastBar=zone.to
   $('from').value=first;$('to').value=lastBar
   repeat=true;loopStyle()
   pos=secs[first-1];queued=false;shown=-1
   draw(pos)
  }
  pass=1
  snapshot=tracks.map(t=>({solo:t.solo,mute:t.mute}))
  tracks.forEach(t=>{t.solo=t.mute=false})
  on=true;$('noEcho').disabled=part.disabled=split.disabled=$('headphones').disabled=$('speakers').disabled=true
  go.textContent='Stop singing';go.setAttribute('aria-pressed','true')
  status.textContent='Connecting mic…';hint.textContent=speakers?'Allow microphone access. Start at low volume.':'Allow microphone access and keep your headphones on.'
  log.open=false;log.hidden=true;display('singPitch','—');display('singBeat','—');display('singNote','Ready')
  showPass()
  const playback=startPlayback()
  if(zone)go.scrollIntoView?.({block:'center'})
  return playback
 }
 panel.ontoggle=()=>{if(!panel.open&&on)pauseAudio()}
 document.addEventListener('visibilitychange',()=>{if(document.hidden&&on)pauseAudio()})
 return {listen,tick,startTime,release,nextPass,get enabled(){return on},get speakerMode(){return on&&speakers},gain:i=>!on?1:speakers?(voice===i?0:.5):voice===i?($('guideVoice').checked?.22:0):1}
})()

$('phonePlay').onclick=()=>$('play').click()
$('phoneScore').onclick=()=>document.querySelector('article').scrollIntoView({block:'start'})
$('phoneMixer').onclick=()=>document.querySelector('aside').scrollIntoView({block:'start'})
$('phoneSing').onclick=()=>{
 $('sing').open=true
 $('sing').scrollIntoView({block:'start'})
}
window.addEventListener('resize',()=>{shown=-1;draw(+$('seek').value)})
