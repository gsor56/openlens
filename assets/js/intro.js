(() => {
 'use strict';
 const $=selector=>document.querySelector(selector);
 const panel=$('#launch-intro'), welcome=$('#welcome'), messages=$('#messages'), scroll=$('#messages-scroll');
 const copy=$('.launch-copy'), slide=$('#launch-slide'), tryButton=$('#launch-try'), badge=$('#launch-badge');
 const logoButton=$('#launch-logo-button'), logoMotion=$('.launch-logo-motion'), qwenLogo=$('#launch-qwen');
 const hostedLogo=$('#launch-hosted-logo'), mark=$('#launch-mark'), decorations=[...panel.querySelectorAll('.launch-orbit-card')];
 const motion=matchMedia('(prefers-reduced-motion: reduce)'), rotationMs=6200;
 const seenKey='openlens_seen_30b_intro', eggsKey='openlens.launch-eggs.v1';
 const makers={qwen:['Qwen','prism'],nvidia:['NVIDIA','rise'],'black-forest-labs':['Black Forest Labs','ripple'],
  bigcode:['BigCode','glitch'],fastino:['Fastino','spring'],google:['Google','orbit'],minimaxai:['MiniMax','fold'],
  mistralai:['Mistral AI','spark'],moonshotai:['Moonshot AI','orbit'],'perplexity-ai':['Perplexity','prism'],
  poolside:['Poolside','ripple'],snowflake:['Snowflake','snow'],'stepfun-ai':['StepFun','step'],
  thinkingmachines:['Thinking Machines','fold'],'z-ai':['Z.ai','glitch']};
 const gpuSlides=[{id:'qwen4-35b-a3b',name:'Qwen4 35B',size:'35B',context:'16K',maker:'qwen',accent:'#7363f5',halo:'#4ed3c7'},
  {id:'qwen3-30b-a3b',name:'Qwen3 30B',size:'30B',context:'16K',maker:'qwen',accent:'#7655ef',halo:'#55bbdb'}];
 const qwen=gpuSlides[0];
 const qwenStates={setup:['Pending','Not live in OpenLens yet. Fast CPU answers in the meantime.'],
  sleeping:['Sleeping','The dual-T4 engine is asleep. Fast CPU answers until the GPU is ready.'],
  waking:['Waking…','The dual-T4 engine is starting. Fast CPU answers while it warms up.'],
  live:['Live','This model is serving chat on two T4 GPUs.']};
 let seen=false, hiding=null, timer=null, index=0, slides=[...gpuSlides], gpu={}, returnScroll=null, drag=null;
 let hoverPause=false, focusPause=false, suppressClickUntil=0, tapTime=0, tapCount=0, effectTimer=null, animation=null;
 let frame=0, offsetX=0, offsetY=0, speedX=0, speedY=0, targetX=0, targetY=0;
 const eggs=new Set();
 try{
  seen=localStorage.getItem(seenKey)==='1';
  const stored=JSON.parse(localStorage.getItem(eggsKey)||'[]');
  if(Array.isArray(stored))stored.filter(value=>typeof value==='string').slice(-120).forEach(value=>eggs.add(value));
 }catch{}
 const empty=()=>$('.chat-main').classList.contains('is-empty');
 const isOpen=()=>!panel.hidden&&!panel.inert;
 const color=(value,fallback)=>/^#[a-f0-9]{6}$/i.test(value)?value:fallback;
 const current=()=>slides[index]||qwen;
 const logoFiles=Object.freeze({minimaxai:'minimaxai.png',mistralai:'mistralai.png',moonshotai:'moonshotai.png',nvidia:'nvidia.png',
  bigcode:'bigcode.png',fastino:'fastino.png',google:'google.png','black-forest-labs':'black-forest-labs.png',
  'perplexity-ai':'perplexity-ai.png',poolside:'poolside.png',snowflake:'snowflake.png','stepfun-ai':'stepfun-ai.png',
  thinkingmachines:'thinkingmachines.png','z-ai':'z-ai.png'});
 const vendor=model=>model.maker||model.id.replace(/^nvidia:/,'').split('/')[0];
 function schedule(){
  clearTimeout(timer);
  if(isOpen()&&slides.length>1&&!motion.matches&&!hoverPause&&!focusPause&&!drag&&!document.hidden&&!$('dialog[open]')){
   timer=setTimeout(()=>move(1,false),rotationMs);
  }
 }
 function clearEffect(){
  clearTimeout(effectTimer);animation?.cancel();animation=null;delete panel.dataset.egg;tapCount=0;
 }
 function renderSlide(announce=false){
  const model=current(), maker=vendor(model), isQwen=maker==='qwen';
  const [name]=makers[maker]||['Third-party'];
  const preset=gpu[model.id]||{}, [qwenBadge,qwenDescription]=qwenStates[preset.status]||qwenStates.setup;
  slide.setAttribute('aria-live',announce?'polite':'off');slide.setAttribute('aria-label',(index+1)+' of '+slides.length);
  $('#launch-count').textContent=(index+1)+' / '+slides.length;
  $('#launch-title').textContent=model.name;
  $('#launch-description').textContent=isQwen?qwenDescription:model.description||model.kind||'Third-party model';
  badge.textContent=isQwen?qwenBadge:model.badge||'Not verified';
  badge.dataset.status=isQwen?preset.status||'setup':model.status||'unverified';
  badge.title=isQwen?qwenDescription:model.note||'';
  panel.dataset.slide=model.id;panel.dataset.brand=isQwen?'qwen':'hosted';
  panel.style.setProperty('--launch-brand',color(model.accent,qwen.accent));
  panel.style.setProperty('--launch-halo',color(model.halo,qwen.halo));
  logoButton.setAttribute('aria-label',`${name} logo`);
  const src=logoFiles[maker];
  qwenLogo.hidden=!isQwen;
  mark.textContent=model.mark||name.slice(0,2);
  if(hostedLogo.dataset.maker!==maker){
   hostedLogo.dataset.maker=maker;hostedLogo.hidden=true;
   if(src){
    hostedLogo.src='../assets/model-marks/'+src;
    hostedLogo.decode().then(()=>{
     if(hostedLogo.dataset.maker===maker&&vendor(current())===maker){hostedLogo.hidden=false;mark.hidden=true;}
    }).catch(()=>{});
   }else hostedLogo.removeAttribute('src');
  }
  mark.hidden=isQwen||!hostedLogo.hidden;
  const chips=isQwen?[model.name+'-A3B','2× T4',model.context+' context',qwenBadge]:
   [name,model.kind,'Third-party model',model.ready?'Available in OpenLens':model.badge];
  decorations.forEach((element,position)=>{element.textContent=chips[position]||'';});
  tryButton.hidden=isQwen?!preset.selectable:!model.ready;
  $('#launch-try-label').textContent=isQwen?'Try '+model.size:'Use this model';
  $('#launch-swipe').hidden=slides.length<2;
 }

 function move(delta,announce=true){
  if(slides.length<2)return;
  clearEffect();index=(index+delta+slides.length)%slides.length;renderSlide(announce);
  if(!motion.matches&&isOpen())copy.animate([{opacity:.32,translate:`${Math.sign(delta)*26}px`},{opacity:1,translate:'0px'}],{duration:260,easing:'ease-out'});
  schedule();
 }
 function step(){
  speedX=(speedX+(targetX-offsetX)*.085)*.76;speedY=(speedY+(targetY-offsetY)*.085)*.76;
  offsetX+=speedX;offsetY+=speedY;
  panel.style.setProperty('--parallax-x',offsetX.toFixed(2)+'px');panel.style.setProperty('--parallax-y',offsetY.toFixed(2)+'px');
  frame=Math.abs(targetX-offsetX)+Math.abs(targetY-offsetY)+Math.abs(speedX)+Math.abs(speedY)>.08?requestAnimationFrame(step):0;
 }
 function aim(horizontal,vertical){if(motion.matches||!isOpen())return;targetX=horizontal;targetY=vertical;if(!frame)frame=requestAnimationFrame(step);}
 function reveal(){
  const model=current(), id=model.id, now=performance.now();
  if(eggs.has(id))return;
  tapCount=now-tapTime<950?tapCount+1:1;tapTime=now;
  if(tapCount<4){schedule();return;}
  eggs.add(id);try{localStorage.setItem(eggsKey,JSON.stringify([...eggs].slice(-120)));}catch{}
  const effect=makers[vendor(model)]?.[1]||'spring';
  const seed=[...id].reduce((total,letter)=>total+letter.charCodeAt(0),0);
  const height=34+(seed%17), angle=9+(seed%15), direction=seed%2?1:-1;
  const transforms={rise:[`perspective(440px) translateY(-${height}px) rotateY(${direction*280}deg) rotateZ(${angle}deg) scale(1.17)`,
    `perspective(440px) translateY(-18px) rotateY(${direction*540}deg) rotateZ(-${angle}deg)`,
    `perspective(440px) rotateY(${direction*720}deg)`],
   prism:[`translateY(-18px) rotate(${direction*angle}deg) scale(1.34)`,`rotate(${-direction*angle}deg) scale(1.15)`],
   ripple:['scaleX(1.33) scaleY(.74)','scaleX(.82) scaleY(1.25)','scale(1.09)'],
   glitch:[`translateX(${direction*19}px) skewX(${angle}deg)`,`translateX(${-direction*23}px) skewX(-${angle}deg)`,'translateX(8px) skewX(11deg)'],
   spring:[`translateY(-${height}px) scaleY(1.17)`,'translateY(4px) scaleY(.78)','translateY(-15px)'],
   orbit:[`translate(${direction*27}px,-${height}px) rotate(${direction*85}deg)`,`translate(${-direction*31}px,-26px) rotate(${direction*220}deg)`,`rotate(${direction*360}deg)`],
   fold:[`perspective(340px) rotateX(${direction*130}deg) translateZ(20px)`,`perspective(340px) rotateX(${direction*260}deg)`,`rotateX(${direction*360}deg)`],
   spark:['scale(.78)',`translateY(-${height}px) rotate(${angle}deg) scale(1.28)`,'scale(1.06)'],
   snow:[`translate(${-direction*24}px,-${height}px) rotate(${direction*130}deg)`,`translate(${direction*20}px,-16px) rotate(${direction*248}deg)`,`rotate(${direction*360}deg)`],
   step:[`translate(${direction*13}px,-17px)`,`translate(${direction*25}px,-34px)`,`translate(${-direction*16}px,-14px)`]};
  panel.dataset.egg=effect;
  if(!motion.matches)animation=logoMotion.animate(['none',...transforms[effect],'none'].map(transform=>({transform})),
   {duration:effect==='rise'?1550:1100,easing:effect==='step'?'steps(6,end)':'ease-in-out'});
  effectTimer=setTimeout(clearEffect,1650);schedule();
 }
 panel.addEventListener('click',event=>{
  if(performance.now()<suppressClickUntil||event.target.closest('#launch-try,#launch-dismiss,.launch-navigation'))return;
  reveal();
 });
 panel.addEventListener('pointerdown',event=>{
  if(!event.isPrimary||event.button!==0||event.target.closest('#launch-try,#launch-dismiss,.launch-navigation'))return;
  drag={id:event.pointerId,x:event.clientX,y:event.clientY,moving:false};schedule();
 });
 panel.addEventListener('pointermove',event=>{
  if(drag?.id===event.pointerId){
   const x=event.clientX-drag.x, y=event.clientY-drag.y;
   if(!drag.moving&&Math.abs(x)>8&&Math.abs(x)>Math.abs(y)*1.25){
    drag.moving=true;if(event.pointerType==='mouse')panel.setPointerCapture(event.pointerId);
   }
   if(drag.moving){panel.classList.add('is-dragging');panel.style.setProperty('--launch-drag',`${Math.max(-110,Math.min(110,x*.57))}px`);return;}
  }
  if(event.pointerType!=='mouse')return;
  const bounds=panel.getBoundingClientRect();aim(((event.clientX-bounds.left)/bounds.width-.5)*16,((event.clientY-bounds.top)/bounds.height-.5)*11);
 },{passive:true});
 function endDrag(event){
  if(drag?.id!==event.pointerId)return;
  const distance=event.clientX-drag.x, moved=drag.moving;drag=null;
  panel.classList.remove('is-dragging');panel.style.removeProperty('--launch-drag');
  if(moved)suppressClickUntil=performance.now()+280;
  if(moved&&event.type==='pointerup'&&Math.abs(distance)>=42)move(distance<0?1:-1);
  schedule();
 }
 panel.addEventListener('pointerup',endDrag);panel.addEventListener('pointercancel',endDrag);
 panel.addEventListener('lostpointercapture',event=>{if(event.target===panel)endDrag(event);});
 panel.addEventListener('pointerenter',event=>{if(event.pointerType==='mouse'){hoverPause=true;schedule();}});
 panel.addEventListener('pointerleave',event=>{
  if(event.pointerType==='mouse'&&drag&&!drag.moving)drag=null;
  hoverPause=false;aim(0,0);schedule();
 });
 panel.addEventListener('focusin',event=>{focusPause=event.target!==panel||panel.matches(':focus-visible');schedule();});
 panel.addEventListener('focusout',event=>{if(!panel.contains(event.relatedTarget)){focusPause=false;schedule();}});
 motion.addEventListener('change',()=>{clearEffect();cancelAnimationFrame(frame);frame=0;panel.style.removeProperty('--parallax-x');panel.style.removeProperty('--parallax-y');schedule();});
 document.addEventListener('visibilitychange',schedule);
 document.querySelectorAll('dialog').forEach(dialog=>dialog.addEventListener('close',schedule));
 document.addEventListener('openlens:models',event=>{
  const previous=current().id, count=slides.length;
  gpu=event.detail.gpu;slides=[...gpuSlides,...event.detail.models];
  index=Math.max(0,slides.findIndex(model=>model.id===previous));
  if(current().id!==previous)clearEffect();
  renderSlide();if(count!==slides.length)schedule();
 });
 function show(focus=false){
  clearTimeout(hiding);clearEffect();panel.classList.remove('leaving','ignition');
  if(!empty()&&returnScroll===null)returnScroll=scroll.scrollTop;
  panel.hidden=false;panel.inert=false;welcome.hidden=true;messages.hidden=true;
  index=0;hoverPause=false;focusPause=false;renderSlide();
  if(!motion.matches)requestAnimationFrame(()=>{if(isOpen())panel.classList.add('ignition');});
  if(focus)panel.focus({preventScroll:true});
  seen=true;try{localStorage.setItem(seenKey,'1');}catch{}
  schedule();
 }
 function hide(isEmpty,restore=false){
  welcome.hidden=!isEmpty;messages.hidden=false;
  if(!restore)returnScroll=null;
  if(!isOpen())return;
  clearEffect();panel.inert=true;panel.classList.add('leaving');schedule();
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
 $('#launch-previous').addEventListener('click',()=>move(-1));
 $('#launch-next').addEventListener('click',()=>move(1));
 $('#launch-replay').addEventListener('click',()=>{
  document.dispatchEvent(new CustomEvent('openlens:launch-replay'));show(true);
 });
 panel.addEventListener('keydown',event=>{
  if(event.key==='Escape'){event.preventDefault();dismiss();}
  if(['ArrowLeft','ArrowRight'].includes(event.key)){event.preventDefault();move(event.key==='ArrowLeft'?-1:1);}
 });
 tryButton.addEventListener('click',()=>{
  document.dispatchEvent(new CustomEvent('openlens:try-model',{detail:{id:current().id}}));hide(empty(),true);
 });
 if(!seen&&empty())show();
})();
