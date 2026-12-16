/* OpenLens — MIT License. Shared navigation and small, local-only interactions. */
(() => {
 const root = new URL('../../', document.currentScript.src);
 const reduced = matchMedia('(prefers-reduced-motion: reduce)');
 const loadingLines=[
  'Did you know? OpenLens is free and MIT licensed.',
  'Did you know? Your chat history stays in this browser.',
  'Did you know? OpenLens can search the live web and show its sources.',
  'Did you know? You can export or clear saved conversations at any time.',
  'Did you know? OpenLens brings notes, research, and developer tools together.',
  'Did you know? You can choose a model from the chat settings.',
  'Did you know? Research can open sources for a closer read.',
  'Did you know? OpenLens supports both light and dark themes.',
  'Did you know? OpenLens focuses on one flagship open-weight model at a time.',
  'Did you know? You can connect a compatible model endpoint in Settings.',
  'Did you know? The cloud workspace can run commands in a sandbox.',
  'Did you know? You can keep your work local by exporting a conversation.'
 ];
 const loading=document.createElement('div');loading.className='page-loading';loading.setAttribute('role','status');loading.setAttribute('aria-live','polite');loading.innerHTML='<span class="page-loading-mark" aria-hidden="true">◉</span><span class="page-loading-copy"></span>';
 document.body.append(loading);document.querySelector('#ol-preloader')?.remove();
 function showLoading(){let line;try{line=sessionStorage.getItem('openlens.loading-line')||'';}catch{};const choices=loadingLines.filter(item=>item!==line);const next=choices[Math.floor(Math.random()*choices.length)];loading.querySelector('.page-loading-copy').textContent=next;try{sessionStorage.setItem('openlens.loading-line',next);}catch{};loading.classList.add('is-visible');}
 function hideLoading(){loading.classList.remove('is-visible');}
 showLoading();document.title='OpenLens';document.documentElement.classList.add('openlens-ready');
 document.querySelectorAll('.topic-breadcrumb,.topic-pagination').forEach(element=>element.remove());
 document.querySelector('.hero-support')?.remove();
 const homePrompt=document.querySelector('#home-prompt');if(homePrompt){homePrompt.placeholder='What would you like to work on?';homePrompt.setAttribute('aria-label','Your question');}
 const loadingStarted=performance.now();
 function finishInitialLoad(){setTimeout(hideLoading,Math.max(0,420-(performance.now()-loadingStarted)));}
 if(document.readyState==='loading')document.addEventListener('DOMContentLoaded',finishInitialLoad,{once:true});else finishInitialLoad();
 document.addEventListener('click',event=>{const link=event.target.closest('a[href]');if(!link||event.defaultPrevented||event.button!==0||event.metaKey||event.ctrlKey||event.shiftKey||event.altKey||link.target&&link.target!=='_self'||link.hasAttribute('download'))return;const target=new URL(link.href,location.href);if(target.origin!==location.origin||target.pathname===location.pathname&&target.search===location.search)return;event.preventDefault();showLoading();setTimeout(()=>location.assign(target.href),360);},true);
 document.addEventListener('submit',event=>{if(event.target.id==='home-composer')showLoading();},true);
 window.OpenLensDisplayLabel=value=>String(value||'').replace(/Queued on Kaggle/g,'Queued for Cloud GPU').replace(/Kaggle/g,'Cloud GPU').replace(/Altare(?:\.gg)?/g,'OpenLens Router').replace(/InstaBox/g,'OpenLens Cloud VM').replace(/Daytona/g,'Cloud Sandbox').replace(/Cloudflare/g,'secure edge tunnel');
 const theme = document.querySelector('#motion-toggle');
 const themeColor = document.querySelector('meta[name="theme-color"]');
 let dark=true;
 try { dark=localStorage.getItem('openlens.theme')!=='light'; } catch {}
 function applyTheme(){document.documentElement.dataset.theme=dark?'dark':'light';if(themeColor)themeColor.content=dark?'#171717':'#FCFCFC';if(theme){theme.setAttribute('aria-pressed',String(dark));theme.setAttribute('aria-label',dark?'Switch to light theme':'Switch to dark theme');}}
 applyTheme();
 let changingTheme=false;
 function themeRevealFrames(originX,originY,reach){
  const sparks=Array.from({length:64},(_,index)=>({angle:index/64*Math.PI*2,lead:22+Math.random()*68,size:1.4+Math.random()*3}));
  const circle=(centerX,centerY,radius)=>{const size=Math.max(.01,radius).toFixed(2);return 'M '+(centerX-radius).toFixed(2)+' '+centerY.toFixed(2)+' a '+size+' '+size+' 0 1 0 '+(radius*2).toFixed(2)+' 0 a '+size+' '+size+' 0 1 0 '+(-radius*2).toFixed(2)+' 0';};
  return Array.from({length:21},(_,index)=>{const progress=index/20,radius=reach*progress;let path=circle(originX,originY,radius);for(const spark of sparks){const distance=radius+spark.lead*(1-progress);path+=' '+circle(originX+Math.cos(spark.angle)*distance,originY+Math.sin(spark.angle)*distance,spark.size*Math.sin(progress*Math.PI));}return{clipPath:'path("'+path+'")',offset:progress};});
 }
 function themeParticles(originX,originY,toDark){
  const canvas=document.createElement('canvas');canvas.className='theme-particles';canvas.setAttribute('aria-hidden','true');document.body.append(canvas);
  const context=canvas.getContext('2d');if(!context){canvas.remove();return;}
  const ratio=Math.min(devicePixelRatio,2);canvas.width=innerWidth*ratio;canvas.height=innerHeight*ratio;context.scale(ratio,ratio);
  const started=performance.now(),reach=Math.hypot(Math.max(originX,innerWidth-originX),Math.max(originY,innerHeight-originY));
  const particles=Array.from({length:110},(_,index)=>{const angle=index/110*Math.PI*2+Math.random()*.15;return{angle,speed:.72+Math.random()*.42,size:.6+Math.random()*1.8,drift:Math.random()*18};});
  function draw(now){const progress=Math.min(1,(now-started)/950);context.clearRect(0,0,innerWidth,innerHeight);for(const particle of particles){const distance=reach*progress*particle.speed;const opacity=Math.sin(progress*Math.PI)*.65;context.fillStyle=toDark?'rgba(191,211,162,'+opacity+')':'rgba(94,120,76,'+opacity+')';context.beginPath();context.arc(originX+Math.cos(particle.angle)*distance,originY+Math.sin(particle.angle)*distance+Math.sin(progress*8+particle.angle)*particle.drift,particle.size*(1-progress*.5),0,Math.PI*2);context.fill();}if(progress<1)requestAnimationFrame(draw);else canvas.remove();}
  requestAnimationFrame(draw);
 }
 theme?.addEventListener('click',async()=>{
  if(changingTheme)return;
  const bounds=theme.getBoundingClientRect(),originX=bounds.left+bounds.width/2,originY=bounds.top+bounds.height/2;
  const update=()=>{dark=!dark;applyTheme();try{localStorage.setItem('openlens.theme',dark?'dark':'light');}catch{}};
  if(reduced.matches){update();return;}
  changingTheme=true;
  try{
   if(document.startViewTransition){const transition=document.startViewTransition(update);await transition.ready;const radius=Math.hypot(Math.max(originX,innerWidth-originX),Math.max(originY,innerHeight-originY));document.documentElement.animate(themeRevealFrames(originX,originY,radius),{duration:700,easing:'cubic-bezier(.2,.65,.2,1)',pseudoElement:'::view-transition-new(root)'});themeParticles(originX,originY,dark);await transition.finished;}
   else{update();themeParticles(originX,originY,dark);}
  }catch{applyTheme();}finally{changingTheme=false;}
 });
 const triggers=[...document.querySelectorAll('.nav-toggle,[data-open-menu]')];
 if(triggers.length){
  const backdrop=document.createElement('div');backdrop.className='menu-backdrop';backdrop.hidden=true;
  const menu=document.createElement('section');menu.className='site-menu';menu.id='site-menu';menu.hidden=true;menu.setAttribute('role','dialog');menu.setAttribute('aria-modal','true');menu.setAttribute('aria-labelledby','menu-title');
  menu.innerHTML='<div class="menu-heading"><strong id="menu-title">Explore</strong><button type="button" class="icon-button menu-close" aria-label="Close menu">×</button></div><nav class="menu-primary" aria-label="Navigation"></nav><label class="menu-search-label" for="menu-search">Topics</label><input id="menu-search" type="search" placeholder="Find a topic" autocomplete="off"><div class="menu-topics"></div><p class="menu-empty" role="status" hidden>No matching topics.</p>';
  const primary=menu.querySelector('.menu-primary');
  for(const [title,url] of [['Home','./'],['Chat','chat/'],['Docs','architecture/'],['Live','live/'],['Status','status/']]){const a=document.createElement('a');a.textContent=title;a.href=new URL(url,root);primary.append(a);}
  const existing=document.querySelector('.nav nav');
  existing?.querySelectorAll('a').forEach(link=>{if(![...primary.children].some(a=>a.href===link.href))primary.append(link.cloneNode(true));});
  menu.setAttribute('data-lenis-prevent','');
  document.body.append(backdrop,menu);
  let opener=null, inertNodes=[], oldOverflow='';
  function close(){if(menu.hidden)return;menu.hidden=true;backdrop.hidden=true;triggers.forEach(b=>b.setAttribute('aria-expanded','false'));inertNodes.forEach(([el,value])=>el.inert=value);document.body.style.overflow=oldOverflow;opener?.focus();}
  function open(button){opener=button;menu.hidden=false;backdrop.hidden=false;oldOverflow=document.body.style.overflow;document.body.style.overflow='hidden';inertNodes=[...document.body.children].filter(el=>el!==menu&&el!==backdrop).map(el=>[el,el.inert]);inertNodes.forEach(([el])=>el.inert=true);triggers.forEach(b=>b.setAttribute('aria-expanded','true'));menu.querySelector('#menu-search').focus();}
  triggers.forEach(button=>{button.setAttribute('aria-controls','site-menu');button.setAttribute('aria-expanded','false');button.addEventListener('click',()=>menu.hidden?open(button):close());});
  backdrop.addEventListener('click',close);menu.querySelector('.menu-close').addEventListener('click',close);
  menu.addEventListener('click',e=>{if(e.target.closest('a'))close();});
  document.addEventListener('keydown',e=>{if(menu.hidden)return;if(e.key==='Escape'){e.preventDefault();close();}if(e.key==='Tab'){const items=[...menu.querySelectorAll('button,input,a[href]')].filter(el=>el.getClientRects().length);const first=items[0],last=items.at(-1);if(e.shiftKey&&document.activeElement===first){e.preventDefault();last.focus();}else if(!e.shiftKey&&document.activeElement===last){e.preventDefault();first.focus();}}});
  const search=menu.querySelector('#menu-search'),list=menu.querySelector('.menu-topics');
  function filter(){let visible=0;for(const group of list.children){let count=0;group.querySelectorAll('a').forEach(a=>{a.hidden=!a.dataset.search.includes(search.value.trim().toLowerCase());if(!a.hidden)count++;});group.hidden=!count;visible+=count;}menu.querySelector('.menu-empty').hidden=visible>0;}
  search.addEventListener('input',filter);
  fetch(new URL('docs/TOPICS.json',root)).then(response=>{if(!response.ok)throw Error();return response.json();}).then(topics=>{const groups=new Map();for(const topic of topics){let group=groups.get(topic.group);if(!group){group=document.createElement('section');const h=document.createElement('h2');h.textContent=topic.group;group.append(h);groups.set(topic.group,group);list.append(group);}const a=document.createElement('a');a.href=new URL('topics/'+topic.slug+'/',root);a.textContent=topic.title;a.title=topic.summary;a.dataset.search=(topic.title+' '+topic.group+' '+topic.summary).toLowerCase();group.append(a);}filter();}).catch(()=>{menu.querySelector('.menu-empty').textContent='Topics could not load. Refresh to try again.';menu.querySelector('.menu-empty').hidden=false;});
 }
 function animate(el,frames,options={}){if(!reduced.matches&&el.animate)el.animate(frames,{duration:380,easing:'cubic-bezier(.2,.8,.2,1)',...options});}
 let taps=0,lastTap=0;
 document.addEventListener('click',e=>{
  const el=e.target.closest('button,.button,.source-chip,.topic-pagination a');if(!el||el.disabled)return;
  if(el.matches('.assistant-orbit')){
   const now=Date.now();taps=now-lastTap<900?taps+1:1;lastTap=now;
   animate(el,[{transform:'scale(1)'},{transform:'scale(1.35)',offset:.25},{transform:'scale(.86)',offset:.5},{transform:'scale(1.16)',offset:.7},{transform:'scale(1)'}],{duration:650});
   if(taps===5){taps=0;el.classList.add('orbit-eclipse');animate(el,[{transform:'rotate(0deg)'},{transform:'rotate(360deg)'}],{duration:1000});setTimeout(()=>el.classList.remove('orbit-eclipse'),1800);}
  }else if(el.matches('#settings-button,#header-settings'))animate(el,[{transform:'translateY(0) rotate(0)'},{transform:'translateY(-4px) rotate(-12deg)',offset:.4},{transform:'translateY(0) rotate(8deg)',offset:.75},{transform:'none'}]);
  else if(el.matches('#motion-toggle'))animate(el,[{transform:'rotate(0) scale(1)'},{transform:'rotate(180deg) scale(.8)',offset:.5},{transform:'rotate(360deg) scale(1)'}],{duration:550});
  else if(el.matches('.nav-toggle'))animate(el,[{transform:'scaleX(1)'},{transform:'scaleX(.7)',offset:.4},{transform:'scaleX(1)'}]);
  else if(el.matches('#new-chat,.suggestion'))animate(el,[{transform:'translateX(0)'},{transform:'translateX(3px)',offset:.4},{transform:'translateX(0)'}]);
  else animate(el,[{transform:'scale(1)'},{transform:'scale(.94)',offset:.35},{transform:'scale(1)'}],{duration:240});
 });
 // Double-click the welcome heading for a quiet wave; no navigation is delayed.
 document.querySelector('.welcome h1')?.addEventListener('dblclick',function(){animate(this,[{transform:'rotate(0)'},{transform:'rotate(-2deg)',offset:.3},{transform:'rotate(2deg)',offset:.6},{transform:'rotate(0)'}]);});
 document.querySelector('.copy-command')?.addEventListener('click',async function(){try{await navigator.clipboard.writeText(document.querySelector('#install-command').textContent);this.textContent='Copied';}catch{this.textContent='Select text to copy';}setTimeout(()=>this.textContent='Copy',1800);});
})();
