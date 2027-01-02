import assert from 'node:assert/strict'
import fs from 'node:fs'
import vm from 'node:vm'
import {checkMetadata} from '../worker/pieces.js'
const meta={format:'Singen3000-1',sha256:'a'.repeat(64),title:'Original timing fixture',composer:'Test',bpm:60,voices:['S'],starts:[0,1.25,4],printedBars:[1,2],music:[[0,4,0,[60]]],marks:[[1,1],[3,1]],scores:[['iVBORw0KGgo'+'A'.repeat(89),[0,.5,1]]],beatTimes:[0,.5,1.25,2,3.2]}
checkMetadata(meta)
for(const v of [[0,2,3.2],[0,.5,1.25,1.25],[0,.5,1.25,4]]) assert.throws(()=>checkMetadata({...meta,beatTimes:v}),'invalid grid must be refused')
const root=new URL('../../site-source/',import.meta.url)
// Exercise actual member metronome scheduling and count-in at changed rate,
// including seek and loop end. No waveform or score from a real work.
const scheduled=[],ctx=vm.createContext({secs:meta.starts,beatTimes:meta.beatTimes,rate:2,count:2,pos:0,running:true,queued:false,stamp:0,now:()=>0,hi:()=>4,lo:()=>0,bar:t=>t<1.25?0:1,$:id=>({checked:true,value:120}),emit:(...args)=>scheduled.push(args)})
vm.runInContext(fs.readFileSync(new URL('metronome.js',root),'utf8')+'\nwoodClick=(...args)=>emit(...args);',ctx)
vm.runInContext('scheduleTicks(.75,10)',ctx)
assert.deepEqual(scheduled,[[10.25,true],[10.625,false],[11.225,false]])
scheduled.length=0
vm.runInContext('hi=()=>1.25;scheduleTicks(0,20)',ctx)
assert.deepEqual(scheduled,[[20,true],[20.25,false]])
vm.runInContext(fs.readFileSync(new URL('sing-cues.js',root),'utf8')+'\nconst beats=explicitBeats(1).map(t=>t-secs[1]);const cue=playCues({chord:[],barLength:2.75,pulses:beats.length,pulseOffsets:beats},30,rate,emit);',ctx)
assert.equal(vm.runInContext('cue.end',ctx),31.375)
assert.deepEqual(scheduled.slice(2).map(x=>x[0]),[30,30.375,30.975])
// Legacy absence remains supported and produces its original uniform rhythm.
scheduled.length=0
vm.runInContext('beatTimes=null;scheduleTicks(0,40)',ctx)
assert.deepEqual(scheduled,[[40,true]])
console.log('Exact variable beat grid validation, member seek/loop/rate/count-in and legacy fallback passed.')
