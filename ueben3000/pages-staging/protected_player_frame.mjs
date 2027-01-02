/** Same-origin, trusted generic code only; no role or password is sent here. */
import {playerDocument} from './protected_player_data.mjs';
import {playerTemplate} from './protected_template.mjs';
let accepted=false;
const onMessage=e=>{
 if(accepted||e.origin!==location.origin||e.source!==parent||parent===window||e.data?.type!=='ueben-load-player')return;
 accepted=true;window.removeEventListener('message',onMessage);
 try{
  const html=playerDocument(playerTemplate,e.data.summary,e.data.piece);
  // The trusted generic template contains its own restrictive CSP. All score
  // fields are validated and serialized by context, never interpreted as HTML.
  document.open();document.write(html);document.close();
 }catch{
  document.body.textContent='This recording could not be opened safely.';
  parent.postMessage({type:'ueben-player-error'},location.origin);
 }
};
window.addEventListener('message',onMessage);
if(parent!==window)parent.postMessage({type:'ueben-player-ready'},location.origin);
