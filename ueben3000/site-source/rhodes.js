// A soft electric piano. The struck tine loses its bright partials
// quickly while the main tone rings on under the written dynamics.
let rhodesBody,rhodesTine
function playRhodes(notes,v,a,b,start,fin){
 const length=fin-start
 const wave=partials=>ctx.createPeriodicWave(new Float32Array(partials.length),new Float32Array(partials))
 rhodesBody??=wave([0,1,.155,.095,.023,.012])
 rhodesTine??=wave([0,.4,.82,.16,.28,.08])
 const power=level(a,v),scale=.153/Math.sqrt(notes.length)
 for(const pitch of notes){
  const hz=440*2**((pitch-69)/12)
  const damp=2**((pitch-60)/36)
  function strike(wave,freq,amount,decay,attack,tail){
   const tone=ctx.createOscillator(),amp=ctx.createGain(),gain=amp.gain
   tone.setPeriodicWave(wave)
   tone.frequency.value=freq
   tone.connect(amp);amp.connect(bus[v])
   const peak=Math.min(length*.24,attack)
   const volume=t=>scale*amount*level(a+(b-a)*t/length,v)*Math.exp(-t*decay)
   gain.setValueAtTime(0,start)
   gain.linearRampToValueAtTime(volume(peak),start+peak)
   const end=Math.min(length,8/decay)
   for(let t=peak+.12;t<end;t+=.12)gain.linearRampToValueAtTime(volume(t),start+t)
   gain.linearRampToValueAtTime(volume(end),start+end)
   gain.linearRampToValueAtTime(volume(end)*.13,start+end+tail*.48)
   gain.linearRampToValueAtTime(0,start+end+tail)
   tone.start(start);tone.stop(start+end+tail+.01)
   active.add(tone)
   tone.onended=()=>{tone.disconnect();amp.disconnect();active.delete(tone)}
  }
  strike(rhodesBody,hz,1,.32*damp,.008,.18)
  strike(rhodesTine,hz*2.003,.24*power,5.8*damp,.003,.075)
 }
}
