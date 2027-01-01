// No data embedded. Generic private staging player with exact candidate ticket.
const $=id=>document.getElementById(id);
let context,manifest,buffers=[],levels=[],sources=[],gains=[],position=0,wall=0,playing=false,rate=1,loop=null,raf=0,clickNodes=[],clickTimes=[],nextClickIndex=0;
const status=s=>{$('status').textContent=s;};
const sha=async data=>Array.from(new Uint8Array(await crypto.subtle.digest('SHA-256',data)),b=>b.toString(16).padStart(2,'0')).join('');
const end=()=>manifest.metadata.starts.at(-1);
function current(){return playing?Math.min(end(),position+Math.max(0,context.currentTime-wall)*rate):position;}
function stop(){
 if(playing)position=current();playing=false;cancelAnimationFrame(raf);
 for(const n of [...sources,...clickNodes])try{n.stop();}catch{}sources=[];clickNodes=[];
 for(const n of gains)n.disconnect();gains=[];
 $('play').textContent='Play';update();
}
function update(){
 if(!manifest)return;
 const t=current();$('seek').value=String(t);$('time').textContent=t.toFixed(2)+' s';
 const bars=manifest.metadata.starts;let bar=bars.findIndex((v,i)=>i<bars.length-1&&t>=v&&t<bars[i+1]);if(bar<0)bar=bars.length-2;$('bar').textContent='Bar '+manifest.metadata.printedBars[bar];
}
function tick(){
 if(!playing)return;const t=current();
 if(loop&&t>=loop[1]){stop();position=loop[0];start();return;}
 if(t>=end()){stop();position=0;update();return;}
 if($('click').checked)metronome();update();raf=requestAnimationFrame(tick);
}
function metronome(){
 const until=loop?loop[1]:end(),now=context.currentTime;
 // Short lookahead keeps long scores ticking without scheduling hundreds
 // of nodes at once. If a hidden tab lost time, skip past clicks.
 while(nextClickIndex<clickTimes.length&&wall+(clickTimes[nextClickIndex]-position)/rate<now)nextClickIndex++;
 while(nextClickIndex<clickTimes.length&&clickTimes[nextClickIndex]<until&&wall+(clickTimes[nextClickIndex]-position)/rate<now+.22){
  const nextClick=clickTimes[nextClickIndex];
  const n=context.createOscillator(),g=context.createGain(),at=wall+(nextClick-position)/rate;
  n.type='sine';n.frequency.value=880;g.gain.setValueAtTime(.035,at);g.gain.exponentialRampToValueAtTime(.001,at+.035);n.connect(g).connect(context.destination);n.start(at);n.stop(at+.04);clickNodes.push(n);
  n.onended=()=>{const i=clickNodes.indexOf(n);if(i>=0)clickNodes.splice(i,1);n.disconnect();g.disconnect();};
  nextClickIndex++;
 }
}
async function start(){
 if(playing||!manifest)return;await context.resume();
 if(loop&&(position<loop[0]||position>=loop[1]))position=loop[0];
 if(position>=end())position=0;
 wall=context.currentTime+.04;playing=true;
 for(let i=0;i<buffers.length;i++){
  const n=context.createBufferSource(),g=context.createGain();n.buffer=buffers[i];n.playbackRate.value=rate;g.gain.value=levels[i];n.connect(g).connect(context.destination);n.start(wall,Math.min(position,buffers[i].duration-.001));sources.push(n);gains.push(g);
 }
 nextClickIndex=clickTimes.findIndex(t=>t>=position);if(nextClickIndex<0)nextClickIndex=clickTimes.length;if($('click').checked)metronome();
 $('play').textContent='Pause';update();raf=requestAnimationFrame(tick);
}
function change(fn){const was=playing;stop();fn();update();if(was)start();}
function bind(){
 const d=manifest.metadata;
 const beat=60/d.bpm;clickTimes=d.beatTimes||Array.from({length:Math.ceil(end()/beat)},(_,i)=>i*beat).filter(t=>t<end());
 $('title').textContent=d.title;$('composer').textContent=d.composer;$('seek').max=String(end());
 $('mixer').replaceChildren();$('score').replaceChildren();
 for(const [i,name] of d.voices.entries()){
  const row=document.createElement('label'),slider=document.createElement('input');row.textContent=name;slider.type='range';slider.min='0';slider.max='1';slider.step='.01';slider.value='1';slider.dataset.part=String(i);slider.setAttribute('aria-label',name+' volume');
  slider.oninput=()=>{levels[i]=Number(slider.value);if(gains[i])gains[i].gain.value=levels[i];};row.append(slider);$('mixer').append(row);
 }
 for(const system of d.scores){const img=document.createElement('img');img.src='data:image/png;base64,'+system[0];img.alt='Score system';$('score').append(img);}
 for(const id of ['from','to']){$(id).max=String(d.starts.length-1);$(id).value=id==='from'?'1':String(d.starts.length-1);}
 $('loop').textContent='Loop off';$('click').checked=false;$('tempo').value=String(d.bpm);$('tempo').min=String(Math.max(15,Math.round(d.bpm*.5)));$('tempo').max=String(Math.round(d.bpm*1.5));
 $('play').onclick=()=>playing?stop():start();
 $('seek').oninput=()=>{const target=Number($('seek').value);change(()=>position=target);};
 $('tempo').onchange=()=>change(()=>rate=Number($('tempo').value)/d.bpm);
 $('loop').onclick=()=>change(()=>{const a=Number($('from').value),b=Number($('to').value);if(loop){loop=null;$('loop').textContent='Loop off';return;}if(!Number.isInteger(a)||!Number.isInteger(b)||a<1||b<a||b>=d.starts.length){status('Invalid loop bars');return;}loop=[d.starts[a-1],d.starts[b]];position=loop[0];$('loop').textContent='Loop on';});
 $('click').onchange=()=>change(()=>{});
 $('lock').onclick=()=>{stop();context.close();manifest=null;buffers=[];levels=[];$('score').replaceChildren();$('mixer').replaceChildren();$('player').hidden=true;$('open-form').hidden=false;$('title').textContent='';$('composer').textContent='';status('Locked');};
 $('player').hidden=false;$('open-form').hidden=true;update();status('Ready');
}
$('open-form').onsubmit=async e=>{
 e.preventDefault();$('load').disabled=true;status('Checking private candidate…');
 const source=$('source').value.trim(),candidate=$('candidate').value.trim(),ticket=$('ticket').value;
 const headers={'Authorization':'Bearer '+ticket,'X-Source-SHA256':source,'X-Package-SHA256':candidate};
 $('ticket').value='';
 try{
  if(!/^[a-f0-9]{64}$/.test(source)||! /^[a-f0-9]{64}$/.test(candidate))throw Error();
  const get=async action=>{const r=await fetch('/preview-data?action='+action,{headers,cache:'no-store',redirect:'error'});if(!r.ok)throw Error();return r.arrayBuffer();};
  const raw=await get('manifest');if(await sha(raw)!==candidate)throw Error();
  const d=JSON.parse(new TextDecoder().decode(raw));if(d.metadata.sha256!==source||d.format!=='UEBEN-SPLIT-1')throw Error();
  context=new AudioContext();buffers=[];levels=[];
  for(const a of d.audio){
   const b=await get('stem&part='+a.part);if(b.byteLength!==a.bytes||await sha(b)!==a.sha256)throw Error();
   const decoded=await context.decodeAudioData(b);
   if(Math.abs(decoded.duration-d.metadata.starts.at(-1))>.04)throw Error();
   buffers.push(decoded);levels.push(1);
  }
  manifest=d;position=0;rate=1;loop=null;bind();
 }catch{if(context)await context.close().catch(()=>{});context=null;manifest=null;buffers=[];status('Unable to open the exact private candidate.');}
 finally{$('load').disabled=false;}
};
