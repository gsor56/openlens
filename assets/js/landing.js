(() => {
 'use strict';
 const reduced=matchMedia('(prefers-reduced-motion: reduce)');
 const videos=[...document.querySelectorAll('[data-preview-video]')];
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
 const details={gpu:'A larger model, when cloud capacity is available.',fast:'A compact fallback, ready when the GPU is sleeping.',hosted:'Choose a hosted model for the task at hand.'};
 document.querySelectorAll('[data-tier]').forEach(button=>button.addEventListener('click',()=>{document.querySelectorAll('[data-tier]').forEach(item=>item.setAttribute('aria-pressed',String(item===button)));document.querySelector('#tier-detail').textContent=details[button.dataset.tier];}));
 window.OpenLensPresence?.onUpdate(({data,connected})=>{
  const gpu=data?.gpu;
  const metrics=Object.entries(data?.metrics||{}).find(([id])=>id===(gpu?.model_id||''))||Object.entries(data?.metrics||{}).find(([id])=>id==='fast')||Object.entries(data?.metrics||{})[0];
  if(metrics){document.querySelector('#capacity-speed').textContent=Number(metrics[1].avg_tok_s).toFixed(1);document.querySelector('#capacity-model').textContent=metrics[0]==='fast'?'Fast CPU':metrics[0].includes('qwen')?'OpenLens GPU':'Hosted model';document.querySelector('#capacity-detail').textContent=(metrics[1].median_ttft_ms/1000).toFixed(1)+'s median TTFT';document.querySelector('#capacity-source').textContent=connected?'LIVE ↗':'LAST SNAPSHOT ↗';}
 });
 if(reduced.matches)return;
 const lensMap=document.createElement('canvas');lensMap.width=128;lensMap.height=128;
 const lensContext=lensMap.getContext('2d');
 if(lensContext){
  const pixels=lensContext.createImageData(128,128);
  for(let row=0;row<128;row++)for(let column=0;column<128;column++){
   const horizontal=column/127*2-1,vertical=row/127*2-1,offset=(row*128+column)*4;
   const edge=Math.max(0,(Math.abs(horizontal)-.45)/.55);
   pixels.data[offset]=128+Math.sign(horizontal)*Math.sin(edge*Math.PI)*(1-Math.pow(vertical,8))*120;
   pixels.data[offset+1]=128;pixels.data[offset+2]=128;pixels.data[offset+3]=255;
  }
  lensContext.putImageData(pixels,0,0);
  const namespace='http://www.w3.org/2000/svg',svg=document.createElementNS(namespace,'svg');
  svg.classList.add('scroll-lens-map');svg.setAttribute('aria-hidden','true');
  svg.innerHTML='<defs><filter id="scroll-lens" x="-3%" y="-3%" width="106%" height="106%" color-interpolation-filters="sRGB"><feImage width="100%" height="100%" preserveAspectRatio="none" result="curve"/><feDisplacementMap in="SourceGraphic" in2="curve" scale="0" xChannelSelector="R" yChannelSelector="G"/></filter></defs>';
  const lensImage=svg.querySelector('feImage'),main=document.querySelector('#main');
  lensImage.setAttribute('href',lensMap.toDataURL());document.body.append(svg);
  main.classList.add('scroll-lens-enabled');
  function positionLens(){lensImage.setAttribute('width',String(main.clientWidth));lensImage.setAttribute('height',String(innerHeight));lensImage.setAttribute('y',String(-main.getBoundingClientRect().top));}
  positionLens();addEventListener('resize',positionLens,{passive:true});
  const displacement=svg.querySelector('feDisplacementMap');let previousScroll=scrollY,strength=0,lensFrame=0;
  function settleLens(){strength*=.93;displacement.setAttribute('scale',strength.toFixed(2));if(strength>.1)lensFrame=requestAnimationFrame(settleLens);else{displacement.setAttribute('scale','0');lensFrame=0;}}
  addEventListener('scroll',()=>{const movement=Math.abs(scrollY-previousScroll);previousScroll=scrollY;if(reduced.matches)return;positionLens();strength=Math.min(innerWidth<768?38:72,strength+movement*.8);if(!lensFrame)lensFrame=requestAnimationFrame(settleLens);},{passive:true});
  reduced.addEventListener('change',()=>{if(reduced.matches){cancelAnimationFrame(lensFrame);lensFrame=0;strength=0;displacement.setAttribute('scale','0');}});
 }
 const gsap=window.gsap,ScrollTrigger=window.ScrollTrigger;
 if(gsap&&ScrollTrigger){gsap.registerPlugin(ScrollTrigger);gsap.from('.hero h1,.hero-text,.hero-actions,.hero-meta',{y:16,opacity:0,duration:.8,stagger:.09,ease:'power2.out'});gsap.utils.toArray('.section-heading,.principle-card,.architecture-inner,.capacity>div,.capacity-card').forEach(element=>gsap.from(element,{y:24,opacity:0,duration:.7,ease:'power2.out',scrollTrigger:{trigger:element,start:'top 92%',once:true}}));}
 if(gsap&&ScrollTrigger){document.querySelectorAll('.scene-depth').forEach((scene,index)=>{const angle=index%2?-1:1;gsap.fromTo(scene,{rotationX:9,rotationY:angle*-5,rotationZ:angle*1.5,scale:.91,y:55},{rotationX:0,rotationY:0,rotationZ:0,scale:1,y:0,ease:'none',scrollTrigger:{trigger:scene.parentElement,start:'top 85%',end:'center 48%',scrub:1}});});}
 const lenis=window.Lenis?new window.Lenis({duration:1.05,smoothWheel:true,anchors:true}):null;
 if(lenis){lenis.on('scroll',()=>ScrollTrigger?.update());if(gsap)gsap.ticker.add(time=>lenis.raf(time*1000));else{function raf(time){lenis.raf(time);requestAnimationFrame(raf);}requestAnimationFrame(raf);}document.querySelectorAll('dialog').forEach(item=>item.dataset.lenisPrevent='');}
 if(matchMedia('(hover:hover) and (pointer:fine)').matches){document.querySelectorAll('[data-tilt]').forEach(card=>{card.addEventListener('pointermove',event=>{const box=card.getBoundingClientRect();card.style.transform='perspective(900px) rotateX('+(-(event.clientY-box.top)/box.height+.5)*4+'deg) rotateY('+((event.clientX-box.left)/box.width-.5)*4+'deg)';});card.addEventListener('pointerleave',()=>{card.style.transform='';});});const button=document.querySelector('.hero-cta');button.addEventListener('pointermove',event=>{const bounds=button.getBoundingClientRect();button.style.transform='translate('+((event.clientX-bounds.left-bounds.width/2)*.09)+'px,'+((event.clientY-bounds.top-bounds.height/2)*.1)+'px)';});button.addEventListener('pointerleave',()=>button.style.transform='');}
 document.querySelectorAll('.faq-list details').forEach(item=>{item.querySelector('summary').addEventListener('click',event=>{if(!item.animate)return;event.preventDefault();const open=item.open,start=item.offsetHeight;if(!open)item.open=true;const end=open?item.querySelector('summary').offsetHeight+44:item.offsetHeight;item.style.overflow='hidden';const animation=item.animate({height:[start+'px',end+'px']},{duration:250,easing:'ease-out'});animation.onfinish=()=>{item.open=!open;item.style.overflow='';};});});
 reduced.addEventListener('change',()=>{if(reduced.matches){lenis?.destroy();ScrollTrigger?.getAll().forEach(trigger=>trigger.kill(true));}},{once:true});
})();
