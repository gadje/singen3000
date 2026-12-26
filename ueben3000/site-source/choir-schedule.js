// Keep the Web Audio graph small. The audio clock sets exact note times,
// the page only needs to replenish its queue a few times per second.
const choirQueue=[]
let refillAt=0
function clearChoir(){
 choirQueue.length=0
 refillAt=0
}
function prepareChoir(all=false){
 if(!ctx||!choirQueue.length)return
 const now=ctx.currentTime
 if(!all&&now<refillAt)return
 refillAt=now+.15
 const horizon=all?Infinity:now+3
 while(choirQueue.length&&choirQueue.at(-1).start<=horizon){
  const n=choirQueue.pop()
  if(n.fin>now+.012)n.schedule(Math.max(n.start,now+.004))
 }
}
// Ordinary background playback cannot rely on animation frames.
document.addEventListener('visibilitychange',()=>{
 if(document.hidden&&running&&!coach.enabled)prepareChoir(true)
})
