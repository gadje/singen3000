import fs from 'node:fs'
const panel=fs.readFileSync('sing-panel.html','utf8')
const phoneBar='<style>'+fs.readFileSync('player-mobile.css','utf8')+'</style><div id="phoneBar" role="group" aria-label="Playback and navigation"><button id="phonePlay">Play</button><span id="phoneBarNo">Bar 1</span><button id="phoneScore">Score</button><button id="phoneMixer">Mixer</button><button id="phoneSing">Sing</button></div>'
const script=['choir-schedule.js','rhodes.js','metronome.js','sing-engine.js','sing-cues.js','sing-review.js','sing-ui.js'].map(x=>fs.readFileSync(x,'utf8')).join('\n')
export function addSinging(s){
 const edit=(a,b)=>{
  if(!s.includes(a))throw Error('Missing sing-along hook '+a)
  s=s.replace(a,()=>b)
 }
 s=s.replace('href="library.html">Music library</a>','href="/library">Music Library</a>')
 // Keep the master and per-voice menus in sync, including offline copies.
 const sounds=['Rhodes','Robot Choir']
 const menu=sounds.map(name=>'<option>'+name+'</option>').join('')
 const first=s.indexOf('<option value="Choir">'),last=s.indexOf('<option disabled value="Custom">',first)
 if(first<0||last<0)throw Error('Missing sound menu')
 edit(s.slice(first,last),menu)
 edit("const instruments=['Choir','Robot choir','Sampled choir','Piano','Organ','Violin','Viola','Cello']", 'const instruments='+JSON.stringify(sounds))
 edit("samples['Sampled choir']=samples.Choir",'')
 edit("name==='Choir'?'Original choir':name","name")
 edit('t.instrument=sel',"sel.value='Rhodes';t.instrument=sel")
 edit("tracks.forEach(t=>t.instrument.value='Choir')","tracks.forEach(t=>t.instrument.value='Rhodes')")
 edit(' const keepRobot=tracks.every(isRobot)','')
 edit("  t.instrument.value=keepRobot?'Robot choir':i===n-1?'Piano':'Choir'",'')
 edit("names.every((n,i)=>n===quartet[i])?'Quartet':'Custom'","'Custom'")
 edit("sound==='Quartet'?quartet[i]:sound","sound")
 // The legacy Robot choir path plays each part's full DiffSinger render.
 edit("const isRobot=t=>t.instrument.value==='Robot choir'","const isRobot=t=>t.instrument.value==='Robot Choir'")
 s=s.replace(/^const samples=.*$/m,'const samples={}')
   .replaceAll('Robot choir','Robot Choir').replaceAll('choose Original choir','choose Rhodes')
 edit("t.instrument.value!=='Choir')for(const row", "t.instrument.value!=='Choir'&&t.instrument.value!=='Rhodes')for(const row")
 edit("  if(name==='Choir'){",`  if(name==='Rhodes'){
   if(coach.speakerMode&&coach.gain(v)===0)continue
   choirQueue.push({start,fin,schedule(at){playRhodes(notes,v,a,b,at,fin)}})
   continue
  }
  if(name==='Choir'){`)
 const eighth=s.includes('dotted-quarter BPM')
 edit('<label><input id="stereo"', '<label><input id="metronome" type="checkbox">Metronome</label><label><input id="stereo"')
 edit('function stop(){','function stop(){\n stopTicks();clearChoir()')
 edit('function enqueue(origin,when){','function enqueue(origin,when){\n scheduleTicks(origin,when)')
 edit("function icon(){","function icon(){$('phonePlay').textContent=running||starting?'Pause':'Play';")
 edit("if(shown!==b){","if(shown!==b){$('phoneBarNo').textContent='Bar '+(b+1);")
 if(eighth)edit('> dotted-quarter BPM</label>', '> <span class="beatName">dotted-quarter BPM</span><span class="beatShort" aria-label="dotted-quarter BPM">♩. BPM</span></label>')
 edit('<main>',panel+phoneBar+'\n<main>')
 edit('mix();icon();loopStyle();draw(0);tick()',script.replace('/*threeEighths*/false',String(eighth))+'\nmix();icon();loopStyle();draw(0);tick()')
 edit('!t.solo?0:val/100,','!t.solo?0:val/100*(coach?.gain(i)??1),')
 edit('stamp=ctx.currentTime+.06','stamp=coach.startTime(ctx.currentTime+.06)')
 edit("session.type='playback'\n   if(session.type==='playback')return","session.type=coach.enabled?'play-and-record':'playback'\n   if(coach.enabled||session.type==='playback')return")
 edit("if(!ios)return","if(!ios||coach.enabled)return")
 edit("previousSession!==undefined&&navigator.audioSession.type==='playback'","previousSession!==undefined&&['playback','play-and-record'].includes(navigator.audioSession.type)")
 edit('starting=false;running=false;stop();releaseMedia();','starting=false;running=false;stop();coach.release();releaseMedia();')
 edit("$('play').onclick=async()=>{","$('play').onclick=startPlayback\nasync function startPlayback(){")
 // Ignore sub-millisecond note fragments caused by rounded score times at a loop edge.
 edit('if(a>=b||isRobot(tracks[v]))','if(b-a<.001||isRobot(tracks[v]))')
 // Preserve the original signal path outside speaker-mode singing.
 const start=s.indexOf("  if(name==='Choir'){")
 const end=s.indexOf('   continue\n  }\n  const attack=Math.min(len*.28',start)
 if(start<0||end<0)throw Error('Missing original choir playback block')
 const original=s.slice(start,end)
 edit(original,`  if(name==='Choir'&&coach.speakerMode){
   if(coach.gain(v)===0)continue
   choirQueue.push({start,fin,schedule(start){
   const len=fin-start
${original.slice(original.indexOf('   const g=ctx.createGain()'))}
   }})
   continue
  }
${original}`)
 edit('o.stop(fin+.03)','o.stop(fin+.08)')
 edit('g.gain.linearRampToValueAtTime(0,fin+.024)',`g.gain.linearRampToValueAtTime(vol*.12*level(b,v),fin+.022)
   g.gain.linearRampToValueAtTime(0,fin+.052)`)
 edit('\n}\nfunction refresh(){',`
 choirQueue.sort((a,b)=>b.start-a.start)
 refillAt=0
 prepareChoir(document.hidden===true)
}
function refresh(){`)
 edit('stamp+=(hi()-pos)/rate;pos=lo();queued=false','stamp+=(hi()-pos)/rate;pos=lo();queued=false;coach.nextPass()')
 edit('  await robotStart(id)','  if(!await coach.listen(id)||id!==attempt)return\n  await robotStart(id)')
 edit('function tick(){\n if(running){','function tick(){\n if(running){\n  prepareChoir();coach.tick()')
 edit('document.onkeydown=e=>{if(/INPUT|SELECT/',"document.onkeydown=e=>{if(e.target.closest?.('#sing'))return;if(/INPUT|SELECT/")
 return s
}
