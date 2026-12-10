(() => {
 'use strict';
 const $=selector=>document.querySelector(selector);
 const panel=$('#launch-intro'), welcome=$('#welcome'), messages=$('#messages'), scroll=$('#messages-scroll');
 const controls=$('.launch-controls'), jump=$('#launch-jump'), play=$('#launch-play'), tryButton=$('#launch-try');
 const title=$('#launch-title'), slide=$('#launch-slide'), description=$('#launch-description'), badge=$('#launch-badge');
 const qwenLogo=$('#launch-qwen'), mark=$('#launch-mark'), decorations=[...panel.querySelectorAll('.launch-orbit-card')];
 const motion=matchMedia('(prefers-reduced-motion: reduce)'), seenKey='openlens_seen_30b_intro', rotationMs=6200;
 const vendors={bigcode:'BigCode',fastino:'Fastino',google:'Google',minimaxai:'MiniMax',mistralai:'Mistral AI',moonshotai:'Moonshot AI',
  nvidia:'NVIDIA','perplexity-ai':'Perplexity',poolside:'Poolside',snowflake:'Snowflake','stepfun-ai':'StepFun',thinkingmachines:'Thinking Machines','z-ai':'Z.ai'};
 const qwen={id:'gpu',name:'Qwen3 30B',accent:'#7655ef',halo:'#55bbdb'};
 const qwenStates={setup:['Pending','The private dual-T4 Kaggle engine is pending. Fast CPU remains available.'],
  sleeping:['Sleeping','The private Kaggle engine is asleep. Fast CPU answers until the GPU is ready.'],
  waking:['Waking…','The private Kaggle worker is starting. Fast CPU answers while it warms up.'],
  live:['Live','Qwen3 30B is live through the private Kaggle worker on two T4 GPUs.']};
 let seen=false, hiding=null, timer=null, index=0, slides=[qwen], gpu={}, returnScroll=null, swipe=null;
 let manualPause=false, hoverPause=false, focusPause=false, frame=0, offsetX=0, offsetY=0, speedX=0, speedY=0, targetX=0, targetY=0;
 try{seen=localStorage.getItem(seenKey)==='1';}catch{}
 const empty=()=>$('.chat-main').classList.contains('is-empty');
 const isOpen=()=>!panel.hidden&&!panel.inert;
 const color=(value,fallback)=>/^#[a-f0-9]{6}$/i.test(value)?value:fallback;
 function schedule(){
  clearTimeout(timer);
  play.hidden=motion.matches;
  play.textContent=manualPause?'▶':'Ⅱ';
  play.setAttribute('aria-label',manualPause?'Start automatic model rotation':'Pause automatic model rotation');
  if(isOpen()&&slides.length>1&&!motion.matches&&!manualPause&&!hoverPause&&!focusPause&&!document.hidden&&!$('dialog[open]')){
   timer=setTimeout(()=>move(1,false),rotationMs);
  }
 }
 function renderSlide(announce,animate){
  const model=slides[index]||qwen, isQwen=model.id==='gpu';
  const [qwenBadge,qwenDescription]=qwenStates[gpu.status]||qwenStates.setup;
  const status=isQwen?gpu.status||'setup':model.status||'unverified';
  slide.setAttribute('aria-live',announce?'polite':'off');
  slide.setAttribute('aria-label',(index+1)+' of '+slides.length);
  title.textContent=model.name;
  description.textContent=isQwen?qwenDescription:model.description||model.kind||'NVIDIA Build model';
  badge.textContent=isQwen?qwenBadge:model.badge||'Not verified';
  badge.dataset.status=status;
  badge.title=isQwen?qwenDescription:model.note||'';
  panel.dataset.slide=model.id;panel.dataset.brand=isQwen?'qwen':'nvidia';
  panel.style.setProperty('--launch-brand',color(model.accent,qwen.accent));
  panel.style.setProperty('--launch-halo',color(model.halo,qwen.halo));
  qwenLogo.hidden=!isQwen;mark.hidden=isQwen;mark.textContent=isQwen?'':model.mark||model.name.slice(0,2);
  const chips=isQwen?['Qwen3 30B-A3B','2× T4 · 32 GB VRAM','Private Kaggle worker',qwenBadge]:
   [vendors[model.id.slice(7).split('/')[0]]||'NVIDIA Build',model.kind,'NVIDIA Build · Trial',model.ready?'Streamed text verified':model.badge];
  decorations.forEach((element,position)=>{element.textContent=chips[position]||'';});
  tryButton.hidden=isQwen?!(gpu.selectable&&['live','sleeping'].includes(gpu.status)):!model.ready;
  $('#launch-try-label').textContent=isQwen?'Try 30B':'Use this model';
  controls.hidden=slides.length<2;jump.value=model.id;$('#launch-position').textContent=(index+1)+' / '+slides.length;
  if(animate&&!motion.matches&&isOpen()){
   slide.animate([{opacity:.15,transform:'translateX(12px)'},{opacity:1,transform:'translateX(0)'}],{duration:250,easing:'ease-out'});
  }
 }
 function move(delta,announce=true){
  index=(index+delta+slides.length)%slides.length;renderSlide(announce,true);schedule();
 }
 function step(){
  speedX=(speedX+(targetX-offsetX)*.085)*.76;speedY=(speedY+(targetY-offsetY)*.085)*.76;
  offsetX+=speedX;offsetY+=speedY;
  panel.style.setProperty('--parallax-x',offsetX.toFixed(2)+'px');panel.style.setProperty('--parallax-y',offsetY.toFixed(2)+'px');
  frame=Math.abs(targetX-offsetX)+Math.abs(targetY-offsetY)+Math.abs(speedX)+Math.abs(speedY)>.08?requestAnimationFrame(step):0;
 }
 function aim(horizontal,vertical){if(motion.matches||!isOpen())return;targetX=horizontal;targetY=vertical;if(!frame)frame=requestAnimationFrame(step);}
 panel.addEventListener('pointermove',event=>{
  if(event.pointerType!=='mouse')return;
  const bounds=panel.getBoundingClientRect();aim(((event.clientX-bounds.left)/bounds.width-.5)*16,((event.clientY-bounds.top)/bounds.height-.5)*11);
 },{passive:true});
 panel.addEventListener('pointerenter',event=>{if(event.pointerType==='mouse'){hoverPause=true;schedule();}});
 panel.addEventListener('pointerleave',()=>{hoverPause=false;aim(0,0);schedule();});
 panel.addEventListener('focusin',event=>{focusPause=event.target!==panel;schedule();});
 panel.addEventListener('focusout',event=>{if(!panel.contains(event.relatedTarget)){focusPause=false;schedule();}});
 panel.addEventListener('touchstart',event=>{
  const touch=event.touches[0];swipe=event.touches.length===1&&!event.target.closest('button,select')?{left:touch.clientX,top:touch.clientY}:null;
 },{passive:true});
 panel.addEventListener('touchend',event=>{
  if(!swipe)return;
  const touch=event.changedTouches[0], horizontal=touch.clientX-swipe.left, vertical=touch.clientY-swipe.top;
  swipe=null;if(Math.abs(horizontal)>44&&Math.abs(horizontal)>Math.abs(vertical)*1.4)move(horizontal<0?1:-1);
 },{passive:true});
 panel.addEventListener('touchcancel',()=>{swipe=null;},{passive:true});
 motion.addEventListener('change',()=>{cancelAnimationFrame(frame);frame=0;panel.style.removeProperty('--parallax-x');panel.style.removeProperty('--parallax-y');schedule();});
 document.addEventListener('visibilitychange',schedule);
 document.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('close',schedule));
 document.addEventListener('openlens:models',event=>{
  const previous=slides[index]?.id;
  gpu=event.detail.gpu;slides=[qwen,...event.detail.models];
  index=Math.max(0,slides.findIndex(model=>model.id===previous));
  if([...jump.options].map(option=>option.value).join()!==slides.map(model=>model.id).join()){
   jump.replaceChildren(...slides.map(model=>new Option(model.name,model.id)));
   schedule();
  }
  renderSlide(false,false);
 });
 function show(focus=false){
  clearTimeout(hiding);panel.classList.remove('leaving','ignition');
  if(!empty()&&returnScroll===null)returnScroll=scroll.scrollTop;
  panel.hidden=false;panel.inert=false;welcome.hidden=true;messages.hidden=true;
  index=0;hoverPause=false;focusPause=false;renderSlide(false,false);
  if(!motion.matches)requestAnimationFrame(()=>{if(isOpen())panel.classList.add('ignition');});
  if(focus)panel.focus({preventScroll:true});
  seen=true;try{localStorage.setItem(seenKey,'1');}catch{}
  schedule();
 }
 function hide(isEmpty,restore=false){
  welcome.hidden=!isEmpty;messages.hidden=false;
  if(!restore)returnScroll=null;
  if(!isOpen())return;
  panel.inert=true;panel.classList.add('leaving');schedule();
  const close=()=>{panel.hidden=true;panel.classList.remove('ignition','leaving');if(returnScroll!==null)scroll.scrollTop=returnScroll;returnScroll=null;};
  if(motion.matches)close();else hiding=setTimeout(close,220);
 }
 document.addEventListener('openlens:chat-state',event=>{
  if(!event.detail.empty)hide(false);
  else if(!seen)show();
  else welcome.hidden=isOpen();
 });
 function dismiss(){hide(empty(),true);$('#prompt').focus();}
 $('#launch-dismiss').addEventListener('click',dismiss);
 $('#launch-replay').addEventListener('click',()=>{
  document.dispatchEvent(new CustomEvent('openlens:launch-replay'));show(true);
 });
 $('#launch-prev').addEventListener('click',()=>move(-1));
 $('#launch-next').addEventListener('click',()=>move(1));
 jump.addEventListener('change',()=>{index=Math.max(0,slides.findIndex(model=>model.id===jump.value));renderSlide(true,true);schedule();});
 play.addEventListener('click',()=>{manualPause=!manualPause;hoverPause=false;focusPause=false;schedule();});
 panel.addEventListener('keydown',event=>{
  if(event.key==='Escape'){event.preventDefault();dismiss();}
  if(event.target!==jump&&['ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();move(event.key==='ArrowLeft'?-1:1);}
 });
 tryButton.addEventListener('click',()=>{
  const id=slides[index].id;
  document.dispatchEvent(new CustomEvent('openlens:try-model',{detail:{id}}));
  hide(empty(),true);
 });
 if(!seen&&empty())show();
})();
