const $=id=>document.getElementById(id),tabs=[...document.querySelectorAll('nav button')]
let level=0,bars,ctx,stream,run,revision=0,frame,metroGain,sources=new Set(),taps=[],claps=[]
const melodic=typeof makeMelody==='function'
const isCall=()=>$('mode').value==='call'
const metre=()=>$('metre').value
let swiping=false
const viewport=$('score')
viewport.addEventListener?.('touchstart',()=>{swiping=true},{passive:true})
for(const event of ['touchend','touchcancel'])viewport.addEventListener?.(event,()=>{swiping=false},{passive:true})
function score(){
 $('score').innerHTML='<div class="measure'+(bars.length===2?' pair':'')+'">'+(melodic?melodyStaff:rhythmStaff)(bars)+'</div>'
 const svg=viewport.querySelector?.('svg')
 if(svg)svg.style.setProperty('--staff-width',Math.round(svg.viewBox.baseVal.width*.83)+'px')
 viewport.scrollLeft=0
}
function ready(fresh){
 halt()
 if(fresh)bars=melodic?buildPhrase(bars):makePattern(metre(),+$('bars').value,level,bars)
 tabs.forEach((b,i)=>b.setAttribute('aria-pressed',String(level===i)))
 const beats=groups[metre()],eighth=metre().endsWith('/8')
 $('group').textContent=metre()+' · '+bars.length+(bars.length===1?' bar':' bars')+(eighth?' · '+beats.join(' + '):'')+' · ♩ = '+$('bpm').value
 $('pulses').innerHTML=beats.map(n=>'<span class="big"></span>'+(eighth?'<span></span>'.repeat(n-1):'')).join('')
 if(melodic){
  $('group').textContent+=' · '+bars[0].key+' major'
  $('help').textContent=(isCall()?'Listen, then sing the phrase back on “la”.':'Read each new phrase during its one-bar count-in, then sing. The starting-note cue is optional.')+' Follow the beat through the rests. The phrase repeats until your pitches and entries line up.'
  $('cue').disabled=false;$('pass').hidden=true
  $('startCueOption').hidden=isCall()
 }else $('help').textContent=['Straight quavers/eighth notes, crotchets and longer notes.','Weak beats, isolated offbeat quavers and notes held across a beat.','Includes syncopation, triplets and semiquavers.'][level]+' After one opening count-in, '+(isCall()?'listen once, then clap or say “ta” back straight away.':'clap or say “ta” for each note you see.')+' Stay silent on rests. Match every note within ±0.12 beats to move on. Otherwise the same rhythm comes round again.'
 $('play').textContent='Start';$('hear').hidden=true
 if(melodic)$('status').textContent='Start on '+firstTone().label
 else $('status').textContent=isCall()?'Listen and echo':'Read the rhythm'
 $('feedback').textContent='';$('error').textContent=''
 score()
}
function halt(){
 revision++;cancelAnimationFrame(frame)
 stream?.getTracks().forEach(t=>t.stop());stream=null
 for(const s of sources)try{s.stop()}catch{}
 sources.clear();metroGain?.disconnect?.();metroGain=null;run=null
 if(ctx&&navigator.audioSession)try{navigator.audioSession.type='auto'}catch{}
}
function tap(){
 if(!run?.begin||run.preview)return
 const t=ctx.currentTime-run.begin-run.outputDelay
 if(t<-.2||t>=run.duration||t-(taps.at(-1)??-1)<.06)return
 taps.push(t)
 $('tap').classList.add('hit');setTimeout(()=>$('tap').classList.remove('hit'),90)
}
if(!melodic){
$('tap').onpointerdown=tap
$('tap').onclick=e=>{if(e.detail===0)tap()}
document.addEventListener('keydown',e=>{
 if(e.code==='Space'&&run&&!/INPUT|SELECT/.test(e.target.tagName)){
  e.preventDefault();if(!e.repeat)tap()
 }
})
}
function example(when,seconds){
 // A short, pitched drum sound contrasts with the quieter wooden beat.
 const s=ctx.createOscillator(),g=ctx.createGain(),len=Math.min(.25,seconds*.82)
 s.type='triangle';s.frequency.setValueAtTime(406,when);s.frequency.exponentialRampToValueAtTime(320,when+.035)
 g.gain.setValueAtTime(0,when);g.gain.linearRampToValueAtTime(.32,when+.003)
 g.gain.exponentialRampToValueAtTime(.0001,when+len)
 s.connect(g);g.connect(ctx.destination);s.start(when);s.stop(when+len+.01);sources.add(s);s.onended=()=>sources.delete(s)
}
function chime(at){
 // A very light bell, above the pitch of both the drum and the wood click.
 for(const [hz,offset,volume] of [[1046.5,0,.041],[1568,.065,.028]]){
  const s=ctx.createOscillator(),g=ctx.createGain(),t=at+offset
  s.frequency.value=hz
  g.gain.setValueAtTime(0,t);g.gain.linearRampToValueAtTime(volume,t+.009)
  g.gain.exponentialRampToValueAtTime(.0001,t+.21)
  s.connect(g);g.connect(ctx.destination);s.start(t);s.stop(t+.22)
  sources.add(s);s.onended=()=>sources.delete(s)
 }
}
function backing(start,numBars,tick){
 const wood=[woodBuffer(ctx,false),woodBuffer(ctx,true)]
 if(!metroGain){metroGain=ctx.createGain();metroGain.gain.value=$('metro').checked?1:0;metroGain.connect(ctx.destination)}
 const eighth=metre().endsWith('/8')
 let pos=0
 for(let b=0;b<numBars;b++)for(const size of groups[metre()]){
  for(let i=0;i<(eighth?size:1);i++){
   const s=ctx.createBufferSource(),g=ctx.createGain()
   s.buffer=wood[i===0?1:0];g.gain.value=i?.058:pos%bars[0].total===0?.19:.125
   s.connect(g);g.connect(metroGain);s.start(start+pos*tick);sources.add(s);s.onended=()=>sources.delete(s)
   pos+=eighth?6:12
  }
 }
}
$('metro').onchange=()=>{if(metroGain)metroGain.gain.setTargetAtTime($('metro').checked?1:0,ctx.currentTime,.005)}
function microphone(){
 const analyser=ctx.createAnalyser()
 analyser.fftSize=2**Math.ceil(Math.log2(ctx.sampleRate*.10))
 const data=new Float32Array(analyser.fftSize),detect=attacks(),stride=Math.round(ctx.sampleRate*.006)
 const input=ctx.createMediaStreamSource(stream);input.connect(analyser)
 const latency=(stream.getAudioTracks()[0].getSettings?.().latency||0)+Math.max(-200,Math.min(600,+$('delay').value||0))/1000
 let sample=0
 return ()=>{
  analyser.getFloatTimeDomainData(data)
  const end=Math.round(ctx.currentTime*ctx.sampleRate)
  sample=Math.max(sample,end-data.length)
  for(;sample+stride<=end;sample+=stride){
   const t=sample/ctx.sampleRate-run.begin-run.outputDelay-latency
   let sum=0
   for(let j=sample-end+data.length,k=0;k<stride;k++)sum+=data[j+k]**2
   if(detect(Math.sqrt(sum/stride),sample/ctx.sampleRate)&&t>=-.18&&t<run.duration-.025)claps.push(t)
  }
 }
}
function finish(){
 const {expected,beat,preview}=run
 score()
 if(preview){
  if(melodic)$('cue').disabled=false
  halt();$('play').textContent='Start';$('hear').hidden=false
  $('status').textContent='Ready to try again?';return
 }
 if(melodic)return melodyFinish()
 const heard=taps.length?taps:claps
 const {result,extras}=compareHits(expected,heard,beat)
 const close=result.filter(n=>n!==null&&Math.abs(n)<=.12).length
 const hits=$('score').querySelectorAll('[data-hit]')
 hits.forEach((g,i)=>{
  const d=result[i],x=+g.querySelector('ellipse').getAttribute('cx')
  const good=d!==null&&Math.abs(d)<=.12,color=d===null?'#716788':good?'#007765':'#ab315c'
  const mark=document.createElementNS('http://www.w3.org/2000/svg','text')
  for(const [k,v] of Object.entries({x,y:87,fill:color,'text-anchor':'middle','font-size':good?14:10,'font-weight':700}))mark.setAttribute(k,v)
  mark.textContent=d===null?'–':good?'✓':(d<0?'−':'+')+Math.abs(d).toFixed(2).slice(1)
  g.append(mark)
 })
 const matched=close===result.length&&!extras
 if(matched){
  bars=makePattern(metre(),bars.length,level,bars)
  score()
 }
 $('feedback').textContent=matched?'In time · New rhythm':!heard.length?'Same rhythm · Clap, say “ta” or tap the pad.':'Same rhythm · '+close+' of '+result.length+' in time'+(extras?' · '+extras+' extra':'')+' · − early, + late, dash for a missed note.'
 const at=run.begin+run.duration
 if(matched&&$('chime').checked)chime(Math.max(at,ctx.currentTime+.005))
 schedule(at,false,run.read,true,matched?'Next rhythm':'Same rhythm')
}
function schedule(at,preview,read,precounted=false,message='Count in',newPhrase=false){
 taps=[];claps=[]
 const beat=60/Math.max(40,Math.min(140,+$('bpm').value||80)),tick=beat/12,length=bars[0].total*tick,duration=length*bars.length
 const countIn=!precounted||(melodic&&!isCall()&&!preview&&newPhrase)
 const callAt=at+(countIn?length:0)
 const begin=callAt+(isCall()&&!preview?duration:0)
 const events=bars.flatMap((bar,i)=>bar.notes.filter(n=>!n.rest).map(n=>({time:i*length+n.at*tick,len:n.d*tick,m:n.m})))
 const firstCue=melodic&&!isCall()&&!preview&&countIn&&$('startCue').checked
 const cueDuration=firstCue?Math.min(length,groups[metre()].slice(0,2).reduce((sum,n)=>sum+n*6,0)*tick):0
 const rests=melodic?bars.flatMap((bar,i)=>bar.notes.filter(n=>n.rest).map(n=>({time:i*length+n.at*tick,len:n.d*tick}))):[]
 run={events,rests,frames:[],start:at,callAt,begin,preview,duration,beat,tick,message,expected:events.map(n=>n.time),outputDelay:(ctx.outputLatency||0)+(ctx.baseLatency||0),read,cueDuration}
 // The first bar of the next round is already on the audio clock.
 // For a new melody sight-reading phrase that reserved bar is its count-in.
 // Schedule only the remaining bars plus the next reserved bar.
 const musicBars=bars.length*(isCall()&&!preview?2:1)
 backing(at+(precounted?length:0),musicBars+(precounted?(countIn?1:0):preview?1:2),tick)
 if(isCall()||preview){
  for(const e of events)if(melodic)singTone(callAt+e.time,e.len,e.m);else example(callAt+e.time,e.len)
 }else if(firstCue)singTone(at,cueDuration,firstTone().m)

 animate()
}
function animate(){
 if(!run)return
 const {start,begin,duration,tick,preview,outputDelay,read}=run
 const now=ctx.currentTime-outputDelay,elapsed=now-start,turn=now-begin,barLength=bars[0].total*tick
 if(read&&turn>-.4)read()
 // Reserve a small audio scheduling margin after the final response window.
 const edge=begin+duration
 if(ctx.currentTime>edge+duration){ready(false);return}
 if(preview?now>=edge:ctx.currentTime>=edge-.034){finish();return}
 const count=now<run.callAt&&run.callAt>start,listen=turn<0&&!count&&isCall()
 const phase=count?'Count in':listen||preview?'Listen':'Your turn'
 if($('status').textContent!==phase)$('status').textContent=phase
 const p=Math.floor((elapsed%barLength)/(tick*(metre().endsWith('/8')?6:12)))
 Array.from($('pulses').children).forEach((el,i)=>el.classList.toggle('lit',elapsed>=0&&turn<duration&&i===p))
 const pos=count?-1:(listen?now-run.callAt:turn)/duration
 $('score').querySelectorAll('svg').forEach(svg=>{
  const cursor=svg.querySelector('.cursor'),show=pos>=0&&pos<1
  cursor.setAttribute('visibility',show?'visible':'hidden')
  if(show){const left=melodic?Number(svg.dataset.left):47,right=melodic?Number(svg.dataset.right):svg.viewBox.baseVal.width-21,x=left+(right-left)*pos;cursor.setAttribute('x1',x);cursor.setAttribute('x2',x)
   if(!swiping&&svg.clientWidth>viewport.clientWidth){
    viewport.scrollLeft=Math.max(0,x/svg.viewBox.baseVal.width*svg.clientWidth-viewport.clientWidth*.4)
   }
  }
 })
 frame=requestAnimationFrame(animate)
}
async function start(preview=false){
 if(run){ready(false);$('hear').hidden=false;return}
 halt()
 const id=revision
 if(melodic)$('cue').disabled=true
 run={preview};taps=[];claps=[]
 const mic=$('mic').checked&&!preview
 $('play').textContent='Stop';$('hear').hidden=true;$('feedback').textContent='';$('error').textContent=''
 $('status').textContent=mic?'Connecting mic…':'Ready'
 score()
 try{
  if(navigator.audioSession)try{navigator.audioSession.type=mic?'play-and-record':'playback'}catch{}
  ctx??=new (window.AudioContext||window.webkitAudioContext)()
  await ctx.resume();if(id!==revision)return
  if(mic){
   try{
    const input=await navigator.mediaDevices.getUserMedia({audio:{autoGainControl:false,echoCancellation:true,noiseSuppression:false}})
    if(id!==revision){input.getTracks().forEach(t=>t.stop());return}
    stream=input
    input.getAudioTracks()[0].onended=()=>{if(id===revision){ready(false);$('error').textContent='Mic disconnected. Try again or use the tap pad.'}}
    await ctx.resume();if(id!==revision)return
   }catch{
    if(id!==revision)return
    $('error').textContent=melodic?'Mic unavailable. Use Got it to move on.':'Mic unavailable. Tap the pad or press Space for timing feedback.'
   }
  }
  if(melodic)$('pass').hidden=preview||!!stream
  if(window.matchMedia?.('(max-width:900px),(pointer:coarse)')?.matches)$('stage').scrollIntoView?.({block:'start'})
  schedule(ctx.currentTime+.25,preview,stream?(melodic?melodyMic():microphone()):null)
 }catch{
  if(id===revision){ready(false);$('error').textContent='Audio could not start. Open the page in your browser and tap Start again.'}
 }
}
if(melodic)melodySetup()
tabs.forEach((b,i)=>b.onclick=()=>{level=i;ready(true)})
for(const id of ['bars','metre'])$(id).onchange=()=>ready(true)
$('bpm').onchange=()=>{$('bpm').value=Math.min(140,Math.max(40,Math.round(+$('bpm').value||80)));ready(false)}
$('mode').onchange=$('mic').onchange=()=>ready(false)
$('play').onclick=()=>start();$('hear').onclick=()=>start(true)
$('next').onclick=()=>{const resume=run&&!run.preview;ready(true);if(resume)start()}
window.addEventListener('pagehide',()=>ready(false))
document.addEventListener('visibilitychange',()=>{if(document.hidden&&run)ready(false)})
ready(true)
