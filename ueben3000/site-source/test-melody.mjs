import fs from 'node:fs'
import assert from 'node:assert/strict'
const code=['tones.js','sing-engine.js','rhythm.js','melody.js'].map(x=>fs.readFileSync(x,'utf8')).join('\n')
const {groups,ranges,keys,makeMelody,melodyStaff,staffPitch}=new Function(code+';return {groups,ranges,keys,makeMelody,melodyStaff,staffPitch}')()
let cases=0
for(const voice in ranges)for(const [key] of keys[voice])for(const metre in groups)for(const count of [1,2])for(const level of [0,1,2])for(const rhythm of [0,1,2]){
 let bars
 for(let r=0;r<3;r++){
  const prev=bars
  bars=makeMelody(metre,count,level,rhythm,voice,key,prev)
  assert.equal(bars.length,count)
  assert.notEqual(bars[0].phrase,prev?.[0].phrase)
  const ns=bars.flatMap(b=>b.notes.filter(n=>!n.rest))
  assert(ns.length>=3)
  let jump=0
  ns.forEach((n,i)=>{
   assert(n.m>=ranges[voice][0]&&n.m<=ranges[voice][1])
   const pos=staffPitch(n.label)
   assert.equal(n.m,12*(Math.floor(pos/7)+1)+[0,2,4,5,7,9,11][pos%7]+(n.label.includes('♯')?1:n.label.includes('♭')?-1:0))
   if(i){
    const steps=Math.abs(n.degree-ns[i-1].degree)
    assert(steps>0&&steps<=[2,4,5][level])
    assert.notEqual(Math.abs(n.m-ns[i-1].m),6)
    jump=Math.max(steps,jump)
   }
  })
  assert(jump>=[1,3,5][level])
  const svg=melodyStaff(bars)
  assert.equal(svg.match(/<svg/g).length,1)
  assert.equal((svg.match(/class="barline"/g)||[]).length,count-1)
  assert.equal(svg.match(/class="cursor"/g).length,1)
  assert(!/NaN|undefined|Infinity/.test(svg))
  assert.equal(svg.match(/data-hit/g).length,ns.length)
  cases++
 }
}
console.log(cases,'voice, key, metre, length, interval and rhythm combinations passed')
const full=fs.readFileSync('metronome.js','utf8').split('const woodCache')[0]+code+'\n'+fs.readFileSync('melody-mode.js','utf8')+'\n'+fs.readFileSync('rhythm-ui.js','utf8')
let time=0,frame,closed=false,tones=[],take,detune=0
const els={},tabs=[0,1,2].map(()=>({setAttribute(){}}))
class Option{constructor(label,value){this.value=value}}
const el=id=>els[id]??={checked:id==='mic'||id==='startCue',value:({mode:'call',metre:'4/4',bars:1,difficulty:0,bpm:66,delay:0})[id],
 replaceChildren(o){this.value=o.value},children:[],querySelectorAll:()=>[]}
const doc={getElementById:el,querySelectorAll:()=>tabs,addEventListener(){}}
const param=new Proxy({},{get:()=>()=>{}})
const node=()=>({connect(){},disconnect(){},gain:param,frequency:{},start(){},stop(){}})
const ctx={sampleRate:48000,get currentTime(){return time},resume:async()=>{},createBuffer:(c,n)=>({getChannelData:()=>new Float32Array(n)}),createBufferSource:node,createGain:node,
 createOscillator:()=>({...node(),start(t){tones.push([t,this.frequency.value])}}),createMediaStreamSource:node,
 createAnalyser:()=>({getFloatTimeDomainData(a){
  const turn=time-take.begin
  const e=take.events.find(n=>turn>=n.time&&turn<n.time+n.len)
  a.fill(0)
  if(e)for(let k=0;k<a.length;k++)a[k]=.18*Math.sin(2*Math.PI*440*2**((e.m+detune-69)/12)*k/48000)
 }})}
const win={AudioContext:function(){return ctx},addEventListener(){}}
const nav={mediaDevices:{getUserMedia:async()=>({getTracks:()=>[{stop(){closed=true}}],getAudioTracks:()=>[{}]})}}
const state=new Function('document','window','navigator','Option','requestAnimationFrame','cancelAnimationFrame',full+';return ()=>({run,bars})')(doc,win,nav,Option,f=>frame=f,()=>{})
for(const mode of ['call','read'])for(const level of [0,1,2])for(const rhythm of [0,1,2]){
 el('mode').value=mode;el('difficulty').value=rhythm;el('bars').value=2
 tabs[level].onclick()
 tones=[];closed=false
 const phrase=state().bars[0].phrase
 await el('play').onclick()
 assert.equal(el('error').textContent,'')
 take=state().run
 assert.equal(tones.length,mode==='read'?1:take.events.length)
 assert(tones.every(([,hz],i)=>hz===440*2**((take.events[i].m-69)/12)))
 for(detune of [1,0]){
  take=state().run
  for(;state().run===take&&time<take.begin+take.duration+.1;time+=.017)frame()
  assert.equal(phrase===state().bars[0].phrase,detune===1,JSON.stringify([mode,level,rhythm,phrase,el('feedback').textContent]))
  const next=state().run,bar=next.duration/2
  assert(Math.abs(next.begin-next.start-(mode==='read'?(detune===1?0:bar):next.duration))<1e-6)
 }
 await el('play').onclick()
 assert(closed)
}
console.log('Both modes · all 9 level pairings · pitch, retry, advance and mic release passed')
const check=new Function(full.split('const $=id')[0]+';return checkPhrase')()
const phraseTest=(offset,pitch,extra=[])=>{
 const frames=Array.from({length:80},(_,i)=>({t:offset+i*.016,m:60+pitch}))
 return check([{time:0,len:1,m:60}],[...extra,...frames],60/66,[]).matched
}
assert(phraseTest(.19,.52))
assert(phraseTest(-.18,-.52))
assert(phraseTest(0,0,[{t:-.2,m:60}]))
assert(!phraseTest(.25,0))
assert(!phraseTest(0,.7))
assert(!phraseTest(0,-1))
assert(!check([{time:0,len:1,m:60}],[],1,[]).matched)
const steps=[{time:0,len:.6,m:60},{time:.6,len:.6,m:61}]
const vibrato=Array.from({length:75},(_,i)=>({t:i*.016,m:i*.016<.6?60.42:61.05}))
assert(check(steps,vibrato,.8,[]).matched)
console.log('Melody pitch and entry tolerances passed')

// Verify each new sight-reading phrase receives its own full count-in without
// scheduling the already-reserved metronome bar twice. Exercise desktop and
// mobile branches, every metre, both phrase lengths, two tempi and cue states.
const near=(a,b)=>assert(Math.abs(a-b)<1e-6,`${a} != ${b}`)
let clicks=[],stops=0,scrolls=0,noteEvents=[]
ctx.createBufferSource=()=>({...node(),start(t){clicks.push(t)},stop(){stops++}})
ctx.createOscillator=()=>({...node(),start(t){noteEvents.push({start:t,hz:this.frequency.value})},stop(t){if(t===undefined)stops++;else noteEvents.at(-1).stop=t}})
el('stage').scrollIntoView=()=>scrolls++
el('mic').checked=false; el('chime').checked=false; el('mode').value='read'
for(const mobile of [false,true])for(const metre of Object.keys(groups))for(const count of [1,2])for(const bpm of [48,126])for(const cue of [false,true]){
 win.matchMedia=()=>({matches:mobile});el('metre').value=metre;el('bars').value=count;el('bpm').value=bpm;el('startCue').checked=cue
 el('mode').onchange();tabs[0].onclick();clicks=[];noteEvents=[]
 const priorScrolls=scrolls;await el('play').onclick();assert.equal(scrolls-priorScrolls,mobile?1:0)
 let a=state().run,phrase=state().bars[0].phrase,bar=a.duration/count
 near(a.begin-a.start,bar);assert.equal(el('status').textContent,'Count in')
 const cueLen=({'4/4':24,'3/4':24,'6/8':36,'5/8':30,'7/8':24})[metre]*a.tick
 const wantCue=()=>{const r=state().run;near(r.cueDuration,cue?cueLen:0);if(cue){const n=noteEvents.at(-1);near(n.start,r.start);near(n.hz,440*2**((r.events[0].m-69)/12));near(n.stop,n.start+cueLen*.94+.02)}}
 wantCue();assert.equal(noteEvents.length,cue?1:0)
 // Same phrase repeats immediately with no extra cue or duplicate click.
 time=a.begin+a.duration-.02;frame();let b=state().run;near(b.start,a.begin+a.duration);near(b.begin,b.start);assert.equal(state().bars[0].phrase,phrase);assert.equal(noteEvents.length,cue?1:0)
 // Manual Got it advances to a displayed new phrase and its count-in.
 el('pass').onclick();time=b.begin+b.duration-.02;frame();let c=state().run;near(c.start,b.begin+b.duration);near(c.begin-c.start,bar);assert.notEqual(state().bars[0].phrase,phrase);wantCue();assert.equal(noteEvents.length,cue?2:0)
 time=c.start+bar*.4;frame();assert.equal(el('status').textContent,'Count in')
 time=c.begin+.01;frame();assert.equal(el('status').textContent,'Your turn')
 // All click timestamps advance by a single beat or eighth, including count-in.
 const pulse=(metre.endsWith('/8')?6:12)*c.tick
 for(let i=1;i<clicks.length;i++)near(clicks[i]-clicks[i-1],pulse)
 const oldStops=stops;await el('play').onclick();assert(!state().run);assert(stops>oldStops)
 // The manual New phrase button while playing restarts a fresh count-in.
 await el('play').onclick();const initial=state().bars[0].phrase
 el('next').onclick();await new Promise(r=>setImmediate(r));assert.notEqual(state().bars[0].phrase,initial);near(state().run.begin-state().run.start,bar)
 await el('play').onclick();assert(!state().run)
}
console.log('80 sight-reading settings: fresh count-in, continuous clicks, optional cue, repeat, advance, Stop and manual-next passed')

// A cue extending through both compound beats must not register as an early sung note.
el('mic').checked=true;el('metre').value='6/8';el('bars').value=1;el('bpm').value=126;el('startCue').checked=true;el('mode').onchange();tabs[0].onclick();await el('play').onclick();take=state().run
for(time=take.begin-.35;time<take.begin;time+=.017)frame()
assert.equal(take.frames.length,0,'starting cue must not enter the mic score before the response starts')
await el('play').onclick();assert(!state().run)
console.log('Compound-meter count-in excludes pre-entry microphone samples')
