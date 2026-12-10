(() => {
 'use strict';
 const panel=document.querySelector('#launch-intro'), welcome=document.querySelector('#welcome');
 const motion=matchMedia('(prefers-reduced-motion: reduce)');
 const seenKey='openlens_seen_30b_intro';
 let seen=false, hiding=null, frame=0, offsetX=0, offsetY=0, speedX=0, speedY=0, targetX=0, targetY=0;
 try{seen=localStorage.getItem(seenKey)==='1';}catch{}
 function step(){
  speedX=(speedX+(targetX-offsetX)*.085)*.76;speedY=(speedY+(targetY-offsetY)*.085)*.76;
  offsetX+=speedX;offsetY+=speedY;
  panel.style.setProperty('--parallax-x',`${offsetX.toFixed(2)}px`);panel.style.setProperty('--parallax-y',`${offsetY.toFixed(2)}px`);
  frame=Math.abs(targetX-offsetX)+Math.abs(targetY-offsetY)+Math.abs(speedX)+Math.abs(speedY)>.08?requestAnimationFrame(step):0;
 }
 function aim(horizontal,vertical){if(motion.matches||panel.hidden)return;targetX=horizontal;targetY=vertical;if(!frame)frame=requestAnimationFrame(step);}
 panel.addEventListener('pointermove',event=>{
  if(event.pointerType!=='mouse')return;
  const bounds=panel.getBoundingClientRect();aim(((event.clientX-bounds.left)/bounds.width-.5)*16,((event.clientY-bounds.top)/bounds.height-.5)*11);
 },{passive:true});
 panel.addEventListener('pointerleave',()=>aim(0,0));
 motion.addEventListener('change',()=>{cancelAnimationFrame(frame);frame=0;panel.style.removeProperty('--parallax-x');panel.style.removeProperty('--parallax-y');});
 function show(){
  clearTimeout(hiding);panel.classList.remove('leaving','ignition');panel.hidden=false;panel.inert=false;welcome.hidden=true;
  if(!motion.matches)requestAnimationFrame(()=>{if(!panel.hidden&&!panel.inert)panel.classList.add('ignition');});
  seen=true;try{localStorage.setItem(seenKey,'1');}catch{}
 }
 function hide(empty){
  welcome.hidden=!empty;
  if(panel.hidden||panel.inert)return;
  panel.inert=true;panel.classList.add('leaving');
  const close=()=>{panel.hidden=true;panel.classList.remove('ignition','leaving');};
  if(motion.matches)close();else hiding=setTimeout(close,220);
 }
 const empty=()=>document.querySelector('.chat-main').classList.contains('is-empty');
 document.addEventListener('openlens:chat-state',event=>{
  if(!event.detail.empty)hide(false);
  else if(!seen)show();
  else welcome.hidden=!panel.hidden&&!panel.inert;
 });
 document.querySelector('#launch-dismiss').addEventListener('click',()=>{hide(true);document.querySelector('#prompt').focus();});
 document.querySelector('#launch-replay').addEventListener('click',()=>{
  document.dispatchEvent(new CustomEvent('openlens:launch-replay'));
  if(empty()){show();document.querySelector('#launch-try').focus();}
 });
 document.querySelector('#launch-try').addEventListener('click',()=>document.dispatchEvent(new CustomEvent('openlens:try-gpu')));
 if(!seen&&empty())show();
})();
