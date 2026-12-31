(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const videos=[...document.querySelectorAll('[data-preview-video]')];
 const prompt=document.querySelector('#home-prompt'),modelSelect=document.querySelector('#home-model');
 if(prompt&&modelSelect){
  fetch('../backend/nvidia_models.json?v=4').then(response=>response.ok?response.json():null).then(catalog=>{for(const model of catalog?.models||[]){if(model.kind!=='Chat'||!['working','intermittent'].includes(model.status))continue;const id='nvidia:'+model.id;if(!/^nvidia:[a-z0-9_.-]+\/[a-z0-9_.-]+$/.test(id)||[...modelSelect.options].some(option=>option.value===id))continue;const option=document.createElement('option');option.value=id;option.textContent=model.name;modelSelect.append(option);}}).catch(()=>{});
  try{const saved=JSON.parse(localStorage.getItem('openlens.model-choice')||'null');if(saved==='fast'||saved==='qwen4-35b-a3b'||saved==='qwen3-30b-a3b'||/^nvidia:[a-z0-9_.-]+\/[a-z0-9_.-]+$/.test(saved||'')){const option=[...modelSelect.options].find(item=>item.value===(saved==='qwen4-35b-a3b'||saved==='qwen3-30b-a3b'?'gpu':saved));if(option)modelSelect.value=option.value;}}catch{}
  document.querySelectorAll('[data-starter]').forEach(button=>button.addEventListener('click',()=>{prompt.value=button.dataset.starter;prompt.focus();prompt.dispatchEvent(new Event('input',{bubbles:true}));}));
  prompt.addEventListener('keydown',event=>{if(event.key==='Enter'&&!event.shiftKey&&!event.isComposing){event.preventDefault();document.querySelector('#home-composer').requestSubmit();}});
  document.querySelector('#home-composer').addEventListener('submit',event=>{event.preventDefault();const text=prompt.value.trim();if(!text)return;const handoff={prompt:text,search:document.querySelector('#home-search').checked,readPages:document.querySelector('#home-read').checked,model:modelSelect.value,ts:Date.now()};try{sessionStorage.setItem('openlens_handoff',JSON.stringify(handoff));}catch{return;}location.assign('../chat/');});
 }
 function poster(video,show){video.hidden=show;video.nextElementSibling.hidden=!show;if(show)video.pause();}
 function playPreview(video){
  if(reduced.matches){poster(video,true);return;}
  if(!video.dataset.loaded){video.querySelectorAll('source').forEach(source=>source.src=source.dataset.src);video.preload='auto';video.load();video.dataset.loaded='true';}
  poster(video,false);video.play().catch(()=>poster(video,true));
 }
 videos.forEach(video=>{video.muted=true;video.autoplay=true;video.addEventListener('error',()=>poster(video,true));playPreview(video);});
 reduced.addEventListener('change',()=>videos.forEach(playPreview));
 document.addEventListener('visibilitychange',()=>{if(!document.hidden)videos.forEach(playPreview);});
 const dialog=document.querySelector('#screenshot-dialog');
 document.querySelectorAll('[data-zoom]').forEach(link=>link.addEventListener('click',event=>{event.preventDefault();dialog.querySelector('img').src=link.href;dialog.querySelector('img').alt=link.querySelector('img').alt;dialog.showModal();}));
 dialog.querySelector('button').addEventListener('click',()=>dialog.close());dialog.addEventListener('click',event=>{if(event.target===dialog)dialog.close();});
 function screenshotTheme(){const dark=document.documentElement.dataset.theme==='dark';document.querySelectorAll('[data-light]').forEach(image=>{image.src=dark?image.dataset.dark:image.dataset.light;image.closest('a').href=image.src;image.parentElement.querySelectorAll('source').forEach(source=>source.remove());});}
 new MutationObserver(screenshotTheme).observe(document.documentElement,{attributes:true,attributeFilter:['data-theme']});screenshotTheme();
 let demoTimer=null;
 document.querySelector('.demo-search').addEventListener('click',()=>{clearInterval(demoTimer);const nodes=[...document.querySelectorAll('.demo-node')];let step=0;nodes.forEach((node,index)=>node.classList.toggle('active',index===0));demoTimer=setInterval(()=>{step++;nodes.forEach((node,index)=>node.classList.toggle('active',index<=step));if(step===2)clearInterval(demoTimer);},reduced.matches?0:650);});
 const details={gpu:'One open-weight flagship at a time, upgraded as the frontier moves.',fast:'A compact fallback, ready when the GPU is sleeping.',hosted:'Optional existing routes remain available while the flagship is prepared.'};
 document.querySelectorAll('[data-tier]').forEach(button=>button.addEventListener('click',()=>{document.querySelectorAll('[data-tier]').forEach(item=>item.setAttribute('aria-pressed',String(item===button)));document.querySelector('#tier-detail').textContent=details[button.dataset.tier];}));
 window.OpenLensPresence?.onUpdate(({data,connected})=>{
  const gpu=data?.gpu;
  const metrics=Object.entries(data?.metrics||{}).find(([id])=>id===(gpu?.model_id||''))||Object.entries(data?.metrics||{}).find(([id])=>id==='fast')||Object.entries(data?.metrics||{})[0];
  if(metrics){document.querySelector('#capacity-speed').textContent=Number(metrics[1].avg_tok_s).toFixed(1);document.querySelector('#capacity-model').textContent=metrics[0]==='fast'?'Fast CPU':metrics[0].includes('qwen')?'OpenLens GPU':'Hosted model';document.querySelector('#capacity-detail').textContent=(metrics[1].median_ttft_ms/1000).toFixed(1)+'s median TTFT';document.querySelector('#capacity-source').textContent=connected?'LIVE ↗':'LAST SNAPSHOT ↗';}
 });
 if(reduced.matches)return;
 const gsap=window.gsap,ScrollTrigger=window.ScrollTrigger;
 if(gsap&&ScrollTrigger){gsap.registerPlugin(ScrollTrigger);gsap.from('.hero h1,.hero-text,.hero-actions,.hero-meta',{y:16,opacity:0,duration:.8,stagger:.09,ease:'power2.out'});gsap.utils.toArray('.section-heading,.principle-card,.architecture-inner,.capacity>div,.capacity-card').forEach(element=>gsap.from(element,{y:24,opacity:0,duration:.7,ease:'power2.out',scrollTrigger:{trigger:element,start:'top 92%',once:true}}));}
 if(gsap&&ScrollTrigger){document.querySelectorAll('.scene-depth').forEach((scene,index)=>{const angle=index%2?-1:1;gsap.fromTo(scene,{rotationX:9,rotationY:angle*-5,rotationZ:angle*1.5,scale:.91,y:55},{rotationX:0,rotationY:0,rotationZ:0,scale:1,y:0,ease:'none',scrollTrigger:{trigger:scene.parentElement,start:'top 85%',end:'center 48%',scrub:1}});});}
 const lenis=window.Lenis?new window.Lenis({duration:1.05,smoothWheel:true,anchors:true}):null;
 if(lenis){window.OpenLensScroll={velocity:0};lenis.on('scroll',event=>{window.OpenLensScroll.velocity=event.velocity;ScrollTrigger?.update();});if(gsap)gsap.ticker.add(time=>lenis.raf(time*1000));else{function raf(time){lenis.raf(time);requestAnimationFrame(raf);}requestAnimationFrame(raf);}document.querySelectorAll('dialog').forEach(item=>item.dataset.lenisPrevent='');}
 if(matchMedia('(hover:hover) and (pointer:fine)').matches){document.querySelectorAll('[data-tilt]').forEach(card=>{card.addEventListener('pointermove',event=>{const box=card.getBoundingClientRect();card.style.transform='perspective(900px) rotateX('+(-(event.clientY-box.top)/box.height+.5)*4+'deg) rotateY('+((event.clientX-box.left)/box.width-.5)*4+'deg)';});card.addEventListener('pointerleave',()=>{card.style.transform='';});});const button=document.querySelector('.hero-cta');button?.addEventListener('pointermove',event=>{const bounds=button.getBoundingClientRect();button.style.transform='translate('+((event.clientX-bounds.left-bounds.width/2)*.09)+'px,'+((event.clientY-bounds.top-bounds.height/2)*.1)+'px)';});button?.addEventListener('pointerleave',()=>button.style.transform='');}
 document.querySelectorAll('.faq-list details').forEach(item=>{item.querySelector('summary').addEventListener('click',event=>{if(!item.animate)return;event.preventDefault();const open=item.open,start=item.offsetHeight;if(!open)item.open=true;const end=open?item.querySelector('summary').offsetHeight+44:item.offsetHeight;item.style.overflow='hidden';const animation=item.animate({height:[start+'px',end+'px']},{duration:250,easing:'ease-out'});animation.onfinish=()=>{item.open=!open;item.style.overflow='';};});});
 reduced.addEventListener('change',()=>{if(reduced.matches){lenis?.destroy();ScrollTrigger?.getAll().forEach(trigger=>trigger.kill(true));}},{once:true});
})();
