// Half-window normalized difference detector. Downsample to about 12 kHz.
function pitchReader(sampleRate,size){
 const stride=Math.max(1,Math.floor(sampleRate/11025)),sr=sampleRate/stride
 const x=new Float32Array(Math.floor(size/stride)),max=Math.floor(sr/62),d=new Float32Array(max+2)
 const len=Math.min(x.length-max-1,Math.round(sr*.027))
 return (input,target=null)=>{
  let energy=0
  for(let i=0,k=input.length-stride*x.length;i<x.length;i++){
   let v=0
   for(let j=0;j<stride;j++)v+=input[k++]
   x[i]=v/stride;energy+=x[i]*x[i]
  }
  const rms=Math.sqrt(energy/x.length)
  if(rms<.004)return {m:null,rms}
  let acc=0,best=0,limit=max
  for(let lag=1;lag<=limit+1;lag++){
   let sum=0
   for(let j=0;j<len;j++){
    const z=x[j]-x[j+lag];sum+=z*z
   }
   acc+=sum;d[lag]=acc?sum*lag/acc:1
   const i=lag-1
   if(i>=sr/1250&&d[i]<.23&&d[i]<=d[i-1]&&d[i]<d[lag]){
    if(!best){
     best=i
     // A strong upper partial can yield the first dip. Check longer periods
     // only in speaker mode, and only accept a much stronger periodic match.
     if(target===null||sr/i<1.7*440*2**((target-69)/12)||d[i]<.009)break
     limit=Math.min(max,Math.ceil(i*3.1))
    }else if(d[i]<d[best]*.48&&d[best]-d[i]>.009&&
      (Math.abs(i/best-2)<.09||Math.abs(i/best-3)<.12)){
     best=i;break
    }
   }
  }
  if(!best)return {m:null,rms}
  const a=d[best-1],b=d[best],c=d[best+1]
  let period=stride*(best+.5*(a-c)/(a+c-2*b))
  // Refine short periods at the original rate to avoid a high-register bias.
  if(best<40){
   const centre=Math.round(period),length=input.length-centre-3
   const difference=lag=>{
    let total=0
    for(let k=0;k<length;k++){const v=input[k]-input[k+lag];total+=v*v}
    return total
   }
   const l=difference(centre-1),m=difference(centre),r=difference(centre+1)
   if(l+r>2*m)period=centre+Math.max(-1,Math.min(1,.5*(l-r)/(l+r-2*m)))
  }
  const freq=sampleRate/period
  return {m:69+12*Math.log2(freq/440),rms}
 }
}
function medianNote(a){
 if(!a.length)return null
 const v=a.slice().sort((x,y)=>x-y),i=v.length>>1
 return v.length%2?v[i]:(v[i-1]+v[i])/2
}
function singLine(events,voice,upper,convert){
 return events.filter(e=>e[2]===voice&&e[3].length).map(([s,d,v,notes])=>({
  s:convert(s),e:convert(s+d),m:(upper?Math.max:Math.min)(...notes)
 })).sort((a,b)=>a.s-b.s)
}
function assessNote(line,i,frames,speed,origin,until,bpm=60){
 const n=line[i],prev=line[i-1],next=line[i+1]
 const dur=(n.e-n.s)/speed,trim=Math.min(.085,dur*.19)*speed
 const windowFrames=frames.filter(f=>f.t>=n.s+trim&&f.t<n.e-trim)
 const body=windowFrames.filter(f=>f.m!==null)
 // Avoid averaging two competing octaves into a pitch the singer never sang.
 const centre=medianNote(body.map(f=>f.m))
 const divided=body.some(f=>f.speaker)&&body.filter(f=>Math.abs(f.m-centre)>3).length>=body.length*.35
 const unclear=divided||windowFrames.some(f=>f.uncertain)&&(body.length<3||body.length<windowFrames.length*.4)
 const pitch=body.length>=3?Math.round((centre-n.m)*100)/100:null
 let onset=null
 // Mark only audible entries. An unbroken same-pitch vowel gives no timing evidence.
 const left=Math.min(.39,prev?(n.s-prev.s)/speed*.48:.39)
 const right=Math.min(.39,next?(next.s-n.s)/speed*.48:.39,dur*.78)
 if(n.s>=origin-.001&&n.s<until){
  const candidates=[]
  for(let j=0;j<frames.length-1;j++){
   const f=frames[j],g=frames[j+1],dt=(f.t-n.s)/speed
   if(dt< -left||dt>right||f.m===null||g.m===null||Math.abs(f.m-g.m)>.75||(g.t-f.t)/speed>.08)continue
   const before=frames.slice(Math.max(0,j-4),j)
   if(before.length<2||(f.t-before.at(-1).t)/speed>.08)continue
   const prior=medianNote(before.map(x=>x.m).filter(x=>x!==null))
   const attack=before.slice(-2).every(x=>x.m===null&&(!x.uncertain||x.rms<.005))||before.slice(-2).every(x=>x.rms*2.7<Math.min(f.rms,g.rms))
   const near=Math.abs(f.m-n.m)<.8
   const change=prev&&prev.m!==n.m&&near&&prior!==null&&Math.abs(prior-prev.m)<.85&&Math.abs(prior-f.m)>.62&&Math.abs(f.m-n.m)<Math.abs(f.m-prev.m)
   if(change||attack&&(near||!prev||prev.e<n.s-speed*.06))candidates.push(dt)
  }
  if(candidates.length){
   const edges=candidates.filter((x,k)=>!k||x-candidates[k-1]>.09)
   const secondsOff=edges.sort((a,b)=>Math.abs(a)-Math.abs(b))[0]
   onset=Math.round(secondsOff*bpm/60*100)/100
  }
 }
 if(unclear)return {pitch:null,onset:null,uncertain:true}
 return {pitch,onset}
}

// Estimate the part of each microphone window explained by the sounding score.
// Fit sine and cosine independently so an acoustic delay need not be known.
function speakerReader(sr,size,read){
 const clean=new Float32Array(size),basis=new Map()
 const hz=m=>440*2**((m-69)/12)
 // Reuse the same reference waves while a chord is held.
 function reference(freq){
  if(basis.has(freq))return basis.get(freq)
  const c=new Float32Array(size),s=new Float32Array(size)
  const step=2*Math.PI*freq/sr,cs=Math.cos(step),sn=Math.sin(step)
  let a=1,b=0,cc=0,ss=0,sc=0
  for(let i=0;i<size;i++){
   c[i]=a;s[i]=b
   cc+=a*a;ss+=b*b;sc+=a*b
   const next=a*cs-b*sn;b=b*cs+a*sn;a=next
  }
  const ref={c,s,cc,ss,sc,det:cc*ss-sc*sc}
  if(basis.size>=96)basis.delete(basis.keys().next().value)
  basis.set(freq,ref)
  return ref
 }
 function remove(freq){
  const {c,s,cc,ss,sc,det}=reference(freq)
  let xc=0,xs=0
  for(let i=0;i<size;i++){xc+=clean[i]*c[i];xs+=clean[i]*s[i]}
  const u=(ss*xc-sc*xs)/det,v=(cc*xs-sc*xc)/det
  for(let i=0;i<size;i++)clean[i]-=u*c[i]+v*s[i]
 }
 return (input,backing,target)=>{
  const raw=read(input,target)
  const skip={m:null,rms:raw.rms,uncertain:true}
  if(raw.rms<.005)return skip
  if(!backing.size)return raw.m===null?skip:raw
  if(target!==null&&backing.has(target))return skip
  clean.set(input)
  const tones=[],protect=target===null?0:hz(target)
  for(const midi of backing){
   const f=hz(midi)
   for(let h=1;h<=5&&f*h<2200;h++){
    const bin=f*h
    if(protect&&Math.abs(bin-protect)<sr/size*.8)continue
    if(!tones.some(t=>Math.abs(t-bin)<5))tones.push(bin)
   }
  }
  for(const f of tones)remove(f)
  const result=read(clean,target)
  if(result.m===null||result.rms<Math.max(.005,raw.rms*.4))return skip
  for(const note of backing){
   if(Math.abs(result.m-note)<.58)return skip
   // A weak match at a backing harmonic or subharmonic is ambiguous.
   const ratio=hz(result.m)/hz(note),r=Math.max(ratio,1/ratio)
   if(r<5.1&&Math.abs(r-Math.round(r))<.035*r&&
      (result.rms<raw.rms*.68||(result.rms<raw.rms*.78&&(raw.m===null||Math.abs(raw.m-result.m)>.45))))return skip
  }
  if(target!==null&&Math.abs(result.m-target)>3){
   // A stray singer in the backing or one of its overtones can survive subtraction.
   if(raw.m===null||Math.abs(raw.m-result.m)>.65)return skip
   if(tones.some(f=>Math.abs(12*Math.log2(hz(result.m)/f))<.8))return skip
  }
  if(raw.m!==null&&Math.abs(raw.m-result.m)<.38)return raw
  if(raw.m!==null&&Math.abs(raw.m-result.m)>.8&&result.rms>raw.rms*.93)return skip
  return result
 }
}

function accompaniment(events,convert){
 const sorted=events.map(([start,duration,v,p])=>({s:convert(start),e:convert(start+duration),v,p})).sort((a,b)=>a.s-b.s)
 let last=-Infinity,idx=0,live=[]
 return (t,speed,voice,tracks)=>{
  const from=t-.14*speed,to=t+.04*speed
  if(from<last){idx=0;live=[]}
  last=from
  while(idx<sorted.length&&sorted[idx].s<=to)live.push(sorted[idx++])
  live=live.filter(n=>n.e>from)
  const solo=tracks.some(x=>x.solo),notes=new Set()
  for(const {v,p} of live){
   const tr=tracks[v]
   if(v!==voice&&!tr.mute&&(!solo||tr.solo)&&+tr.f.value>0)for(const m of p)notes.add(m)
  }
  return notes
 }
}

// Require a consistent run before showing a large jump on speakers.
// A sustained different note still appears at its measured pitch.
function speakerTrace(){
 let last=null,run=0
 return (f,t,target)=>{
  if(f.m===null||target===null||Math.abs(f.m-target)<=3){
   last=null;run=0;return f
  }
  run=last&&last.target===target&&t>last.t&&t-last.t<.095&&Math.abs(f.m-last.m)<.85?run+1:1
  last={t,target,m:f.m}
  return run>=3?f:{m:null,rms:f.rms,uncertain:true}
 }
}

// One vertical coordinate system for the whole selected part, including rests,
// seeks and repeats. Leave space above the highest note for the bar numbers.
function pitchLayout(line){
 let low=Infinity,high=-Infinity
 for(const {m} of line){low=Math.min(low,m);high=Math.max(high,m)}
 if(!line.length)low=high=60
 const span=high-low,step=Math.min(10,260/Math.max(1,span))
 const height=Math.max(180,Math.ceil(span*step)+56)
 const centre=(low+high)/2
 const y=m=>height/2+6-(m-centre)*step
 return {height,step,y,low,high}
}
