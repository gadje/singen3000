function buildPhrase(previous){
 return makeMelody(metre(),+$('bars').value,level,+$('difficulty').value,$('voice').value,$('key').value,previous)
}
function firstTone(){
 return bars[0].notes.find(n=>!n.rest)
}
function singTone(when,seconds,m,volume=.18){
 const o=ctx.createOscillator(),g=ctx.createGain(),len=seconds*.94
 o.type='triangle';o.frequency.value=440*2**((m-69)/12)
 g.gain.setValueAtTime(0,when)
 g.gain.linearRampToValueAtTime(volume,when+Math.min(.035,len*.21))
 g.gain.linearRampToValueAtTime(volume*.78,when+len*.72)
 g.gain.linearRampToValueAtTime(0,when+len)
 o.connect(g);g.connect(ctx.destination);o.start(when);o.stop(when+len+.02)
 sources.add(o);o.onended=()=>sources.delete(o)
}
function melodyMic(){
 const input=ctx.createMediaStreamSource(stream),analyser=ctx.createAnalyser()
 input.connect(analyser)
 analyser.fftSize=2**Math.ceil(Math.log2(ctx.sampleRate*.042))
 const data=new Float32Array(analyser.fftSize),detect=pitchReader(ctx.sampleRate,data.length)
 const delay=(stream.getAudioTracks()[0].getSettings?.().latency||0)+data.length/ctx.sampleRate/2
 let last=-1
 return ()=>{
  const now=ctx.currentTime
  if(now-last<.014)return
  last=now
  const t=now-run.begin-run.outputDelay-delay-Math.max(-200,Math.min(600,+$('delay').value||0))/1000
  // A count-in cue that reaches the first downbeat must not score itself as an early entry.
  const cueNearEntry=run.cueDuration>0&&run.callAt-run.start-run.cueDuration<.2
  if(t<(cueNearEntry?0:-.2)||t>=run.duration)return
  analyser.getFloatTimeDomainData(data)
  const {m}=detect(data)
  run.frames.push({t,m})
 }
}
function checkPhrase(events,frames,beat,rests){
 const results=events.map((n,i)=>{
  const t=n.time,len=n.len
  const inside=frames.filter(f=>f.t>=t+Math.min(.07,len*.18)&&f.t<t+len*.89)
  const valid=inside.filter(f=>f.m!==null)
  if(!valid.length||valid.length<inside.length*.28)return '–'
  const difference=medianNote(valid.map(f=>f.m))-n.m
  if(Math.abs(difference)>.55)return difference<0?'↑':'↓'
  const early=Math.min(beat*.21,.17)
  const from=Math.max(t-early*2,i?events[i-1].time+events[i-1].len*.5:-.2)
  // One passing pitch during a slide or vibrato isn't a new entry.
  // Before the beat, require the pitch to favour this note over the last.
  const prev=events[i-1]
  const near=frames.filter(f=>f.t>=from&&f.t<t+len&&f.m!==null&&
   Math.abs(f.m-n.m)<.68&&(!prev||f.t>=t||Math.abs(f.m-n.m)<Math.abs(f.m-prev.m)))
  const entry=near.find((f,j)=>f.t>=t||near[j+1]?.t-f.t<=.055)
  if(!entry||entry.t-t>early+.035)return 'late'
  if(entry.t-t< -early-.025)return 'early'
  return '✓'
 })
 const over=rests.some(r=>{
  const middle=frames.filter(f=>f.t>=r.time+r.len*.25&&f.t<r.time+r.len*.8)
  return middle.length>=3&&middle.filter(f=>f.m!==null).length>middle.length*.7
 })
 return {results,over,matched:results.every(x=>x==='✓')&&!over}
}
function melodyFinish(){
 const {events,frames,beat,rests}=run
 const {results,over,matched}=checkPhrase(events,frames,beat,rests)
 const advance=run.manual||!!(run.read&&matched)
 if(advance){
  bars=buildPhrase(bars)
  score()
  if($('chime').checked)chime(Math.max(run.begin+run.duration,ctx.currentTime+.005))
 }else if(run.read){
  $('score').querySelectorAll('[data-hit]').forEach((g,i)=>{
   const mark=document.createElementNS('http://www.w3.org/2000/svg','text')
   const text=results[i],x=g.querySelector('ellipse').getAttribute('cx')
   for(const [k,v] of Object.entries({x,y:146,fill:text==='✓'?'#087260':'#a02c54','font-size':text.length>1?10:15,'font-weight':700,'text-anchor':'middle'}))mark.setAttribute(k,v)
   mark.textContent=text;g.append(mark)
  })
 }
 $('feedback').textContent=advance?'Next phrase · Start on '+firstTone().label:
  !run.read?'Same phrase · Tap Got it to advance after this turn.':
  !frames.some(f=>f.m!==null)?'No clear pitch yet. Try singing closer to the mic.':
  over?'Leave a little space for the rests.':'Same phrase · ↑ sing higher, ↓ sing lower, – unclear.'
 schedule(run.begin+run.duration,false,run.read,true,advance?'Next phrase':'Same phrase',advance)
}
function melodySetup(){
 const voice=$('voice')
 voice.replaceChildren(...Object.entries(ranges).map(([v,[lo,hi]])=>new Option(v+' · '+nameOf(lo)+'–'+nameOf(hi),v)))
 try{const saved=localStorage.getItem('tones-voice');if(Object.hasOwn(ranges,saved))voice.value=saved}catch{}
 const setKeys=()=>$('key').replaceChildren(...keys[voice.value].map(([key])=>new Option(key+' major',key)))
 setKeys()
 voice.onchange=()=>{
  try{localStorage.setItem('tones-voice',voice.value)}catch{}
  setKeys();ready(true)
 }
 $('key').onchange=$('difficulty').onchange=()=>ready(true)
 $('pass').onclick=()=>{if(run){run.manual=true;$('feedback').textContent='New phrase on the next downbeat.'}}
 $('cue').onclick=async()=>{
  if(run)return
  halt()
  const id=revision
  try{
   if(navigator.audioSession)try{navigator.audioSession.type='playback'}catch{}
   ctx??=new (window.AudioContext||window.webkitAudioContext)()
   await ctx.resume()
   if(id===revision)singTone(ctx.currentTime+.04,1.65,firstTone().m)
  }catch{$('error').textContent='Could not play the starting note.'}
 }
}
