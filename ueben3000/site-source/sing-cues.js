// Pick a real vertical sonority, allowing for staggered opening entries.
function rehearsalCues(events,convert,line,start,limit,barLength,pulses){
 const range=events.map(([s,d,v,p])=>({s:convert(s),e:convert(s+d),p})).filter(n=>n.e>start+.001&&n.s<limit-.001)
 const times=[...new Set([start,...range.filter(n=>n.s>start&&n.s<start+barLength*2).map(n=>n.s)])].sort((a,b)=>a-b)
 let chord=[],best=0
 for(const t of times){
  const pitches=[...new Set(range.filter(n=>n.s<=t+.001&&n.e>t+.001).flatMap(n=>n.p))].sort((a,b)=>a-b)
  const classes=new Set(pitches.map(p=>p%12)).size
  if(classes>best){chord=pitches;best=classes}
  if(best>=3)break
 }
 if(!chord.length&&range.length)chord=range.sort((a,b)=>a.s-b.s)[0].p
 const entry=line.find(n=>n.e>start+.001&&n.s<limit-.001)
 return {chord,note:entry?.m,barLength,pulses}
}
function playCues(plan,at,rate,play){
 const stages=[],chordLength=2.5,noteLength=2
 if(plan.chord.length){
  stages.push({at,text:'Chord'})
  for(const m of plan.chord)play(at,chordLength,440*2**((m-69)/12),.17/Math.sqrt(plan.chord.length),false)
  at+=chordLength+.35
 }
 if(plan.note!==undefined){
  stages.push({at,note:plan.note})
  play(at,noteLength,440*2**((plan.note-69)/12),.17,false)
  at+=noteLength+.5
 }
 const start=at,step=plan.barLength/(rate*plan.pulses)
 for(let i=0;i<plan.pulses;i++){
  const tick=start+(plan.pulseOffsets?plan.pulseOffsets[i]/rate:i*step)
  stages.push({at:tick,text:(i+1)+' / '+plan.pulses})
  play(tick,0,0,0,true,i===0)
 }
 return {stages,end:start+plan.barLength/rate}
}
