// A short mallet attack and three quickly damped wood resonances, without reverb.
function woodBuffer(context,down){
 const sr=context.sampleRate,buffer=context.createBuffer(1,Math.ceil(sr*.064),sr)
 const samples=buffer.getChannelData(0),freq=down?540:675
 let seed=381
 for(let i=0;i<samples.length;i++){
  const t=i/sr,x=2*Math.PI*freq*t
  seed=(Math.imul(seed,1664525)+1013904223)>>>0
  const tap=(seed/2147483648-1)*.19*Math.exp(-t*950)
  const body=.62*Math.sin(x)*Math.exp(-t*112)+.28*Math.sin(1.69*x)*Math.exp(-t*185)+.16*Math.sin(2.78*x)*Math.exp(-t*310)
  samples[i]=(tap+body)*Math.min(1,t*1800)*Math.min(1,(samples.length-i)/120)
 }
 return buffer
}
const woodCache=new WeakMap(),ticks=new Set()
function woodClick(at,down,counting=false){
 if(!woodCache.has(ctx))woodCache.set(ctx,[woodBuffer(ctx,false),woodBuffer(ctx,true)])
 const source=ctx.createBufferSource(),level=ctx.createGain(),pool=counting?active:ticks
 source.buffer=woodCache.get(ctx)[+down]
 level.gain.value=(counting?.135:.085)*(down?1.18:1)
 source.connect(level);level.connect(output)
 pool.add(source)
 source.onended=()=>{pool.delete(source);source.disconnect();level.disconnect()}
 source.start(at)
}
function explicitBeats(k){
 return typeof beatTimes!=='undefined'&&Array.isArray(beatTimes)?beatTimes.filter(t=>t>=secs[k]&&t<secs[k+1]):null
}
function pulsesInBar(length,k){
 const exact=Number.isInteger(k)?explicitBeats(k):null
 if(exact&&exact.length)return exact.length
 return /*threeEighths*/false?3:Math.max(1,Math.round(length/rate*+$('speed').value/60))
}
function stopTicks(){
 for(const source of ticks)source.stop()
 ticks.clear()
}
function scheduleTicks(origin,when){
 if(!$('metronome').checked)return
 for(let k=bar(origin);k<count&&secs[k]<hi()-.00001;k++){
  const length=secs[k+1]-secs[k],beats=pulsesInBar(length,k)
  const exact=explicitBeats(k),positions=exact||Array.from({length:beats},(_,i)=>secs[k]+length*i/beats)
  for(let i=0;i<positions.length;i++){
   const s=positions[i]
   if(s>=origin-.00001)woodClick(when+Math.max(0,s-origin)/rate,i===0)
  }
 }
}
$('metronome').onchange=()=>{
 stopTicks()
 if(!running||!$('metronome').checked)return
 const origin=Math.max(pos,now())
 scheduleTicks(origin,stamp+(origin-pos)/rate)
 if(queued)scheduleTicks(lo(),stamp+(hi()-pos)/rate)
}
