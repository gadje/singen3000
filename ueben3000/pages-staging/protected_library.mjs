import {PracticeApi} from './protected_client.mjs';
import {catalogueEntries} from './protected_player_data.mjs';
const $=id=>document.getElementById(id);
const setup=document.documentElement.dataset;
if(setup.localFixture!=='1'&&(!setup.frontendOrigin||location.origin!==setup.frontendOrigin||location.protocol!=='https:')){
 $('login').hidden=true;$('status').textContent='This library must be opened at its approved website address.';throw Error('Inexact frontend origin');
}
const api=new PracticeApi({origin:setup.apiOrigin,localTest:setup.localFixture==='1'});
$('login').hidden=false;
let epoch=0,expires=0,sessionTimer=null,playerTimer=null,entries=[],frame=null,pending=null,canUpload=false;
const status=(text)=>{$('status').textContent=text;};
function setVisible(visible){$('password').type=visible?'text':'password';$('show').textContent=visible?'Hide':'Show';$('show').setAttribute('aria-label',visible?'Hide password':'Show password');}
function closePlayer(){
 pending=null;clearTimeout(playerTimer);playerTimer=null;
 if(frame){try{frame.contentWindow?.disposeProtectedPlayer?.()}catch{}frame.remove();frame=null;}
 $('player').hidden=true;$('grid').hidden=false;document.body.style.overflow='';
}
function clear(){
 ++epoch;clearTimeout(sessionTimer);sessionTimer=null;expires=0;entries=[];canUpload=false;
 closePlayer();$('list').replaceChildren();$('search').value='';$('pdf').value='';$('queue-status').textContent='';$('uploads').hidden=true;$('members').hidden=true;$('login').hidden=false;$('password').value='';setVisible(false);$('unlock').disabled=false;$('upload').disabled=false;
}
function lock(message='Locked. Enter the choir password to continue.',revoke=false){
 clear();status(message);
 if(revoke)api.logout().catch(()=>{});else api.lock();
}
function active(id=epoch){if(id!==epoch||!expires)return false;if(Date.now()>=expires){lock('Your session expired. Enter the choir password again.');return false}return true;}
function renderList(){
 const q=$('search').value.trim().toLocaleLowerCase();const found=entries.filter(x=>(x.title+' '+x.composer).toLocaleLowerCase().includes(q));
 const list=$('list');list.replaceChildren();
 for(const entry of found){
  const button=document.createElement('button');button.type='button';button.className='piece';
  const title=document.createElement('strong');title.textContent=entry.title;
  const detail=document.createElement('span');detail.textContent=entry.composer+' · '+entry.parts+' parts';
  button.append(title,detail);button.addEventListener('click',()=>open(entry));list.append(button);
 }
 $('empty').hidden=found.length!==0;$('empty').textContent=q?'No matching pieces.':'No approved recordings are available.';
}
async function open(entry){
 const id=epoch;if(!active(id))return;closePlayer();status('Opening recording…');
 // A second selection or back-to-list supersedes any late response.
 const request={};pending=request;
 playerTimer=setTimeout(()=>{if(active(id)&&(pending===request||frame)){closePlayer();status('The recording is taking too long. Try again.')}},60000);
 try{
  const piece=await api.piece(entry.id);
  if(!active(id)||pending!==request)return;
  frame=document.createElement('iframe');frame.title='Rehearsal player';frame.setAttribute('sandbox','allow-scripts allow-same-origin');frame.setAttribute('allow','microphone');frame.referrerPolicy='no-referrer';
  pending={summary:entry,piece,id};
  frame.src='./player-frame.html';$('player-frame').append(frame);$('grid').hidden=true;$('player').hidden=false;document.body.style.overflow='hidden';status('Loading rehearsal player…');
 }catch{if(active(id)&&pending===request){closePlayer();if(!api.unlocked())lock('Session ended. Please sign in again.');else status('The recording is unavailable. Try again.');}}
}
window.addEventListener('message',e=>{
 if(e.origin!==location.origin||e.source!==frame?.contentWindow||!active())return;
 if(e.data?.type==='ueben-player-ready'&&pending?.piece&&pending.id===epoch){
  const data=pending;pending=null;frame.contentWindow.postMessage({type:'ueben-load-player',summary:data.summary,piece:data.piece},location.origin);
 }else if(e.data?.type==='ueben-player-loaded'){clearTimeout(playerTimer);playerTimer=null;status('');}
 else if(e.data?.type==='ueben-player-error'){closePlayer();status('The recording could not be opened safely.');}
});
$('show').onclick=()=>setVisible($('password').type==='password');
$('login').onsubmit=async e=>{
 e.preventDefault();clearTimeout(sessionTimer);const id=++epoch;
 const password=$('password').value;$('password').value='';setVisible(false);$('unlock').disabled=true;status('Opening…');
 try{
  const session=await api.unlock(password);if(id!==epoch)return;
  expires=session.expiresAt;canUpload=session.canUpload;
  sessionTimer=setTimeout(()=>{if(id===epoch)lock('Your session expired. Enter the choir password again.')},Math.max(0,expires-Date.now()));
  const data=await api.catalogue();if(!active(id))return;
  entries=catalogueEntries(data);renderList();$('login').hidden=true;$('members').hidden=false;$('uploads').hidden=!canUpload;status('');
 }catch{if(id===epoch){lock('Unable to unlock the library. Check the password and try again.');$('password').focus()}}
 finally{if(id===epoch)$('unlock').disabled=false}
};
$('search').oninput=renderList;
$('back').onclick=()=>{if(active()){closePlayer();status('')}};
$('logout').onclick=$('player-logout').onclick=()=>lock(undefined,true);
$('upload-form').onsubmit=async e=>{
 e.preventDefault();const id=epoch;if(!active(id)||!canUpload)return;const file=$('pdf').files[0];if(!file)return;
 $('upload').disabled=true;$('queue-status').textContent='Submitting PDF…';
 try{
  await api.uploadScore(file,file.name);if(!active(id))return;
  $('pdf').value='';$('queue-status').textContent='Score received. It will be reviewed before rendering or publication.';
 }catch{if(active(id)){if(!api.unlocked())lock('Session ended. Please sign in again.');else $('queue-status').textContent='Unable to submit. Check the PDF or try later.';}}
 finally{if(id===epoch)$('upload').disabled=false}
};
document.addEventListener('visibilitychange',()=>{if(expires)active()});
window.addEventListener('pageshow',e=>{if(e.persisted)lock()});
window.addEventListener('pagehide',()=>lock());
