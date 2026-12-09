/* OpenLens — MIT License. Shared navigation and small, local-only interactions. */
(() => {
 const root = new URL('../../', document.currentScript.src);
 const reduced = matchMedia('(prefers-reduced-motion: reduce)');
 const theme = document.querySelector('#motion-toggle');
 let dark=false;
 try { dark=localStorage.getItem('openlens.theme')==='dark'; } catch {}
 function applyTheme(){document.documentElement.dataset.theme=dark?'dark':'light';if(theme){theme.setAttribute('aria-pressed',String(dark));theme.setAttribute('aria-label',dark?'Switch to light theme':'Switch to dark theme');}}
 applyTheme();
 theme?.addEventListener('click',()=>{dark=!dark;applyTheme();try{localStorage.setItem('openlens.theme',dark?'dark':'light');}catch{}});
 const triggers=[...document.querySelectorAll('.nav-toggle,[data-open-menu]')];
 if(triggers.length){
  const backdrop=document.createElement('div');backdrop.className='menu-backdrop';backdrop.hidden=true;
  const menu=document.createElement('section');menu.className='site-menu';menu.id='site-menu';menu.hidden=true;menu.setAttribute('role','dialog');menu.setAttribute('aria-modal','true');menu.setAttribute('aria-labelledby','menu-title');
  menu.innerHTML='<div class="menu-heading"><strong id="menu-title">Explore</strong><button type="button" class="icon-button menu-close" aria-label="Close menu">×</button></div><nav class="menu-primary" aria-label="Navigation"></nav><label class="menu-search-label" for="menu-search">Topics</label><input id="menu-search" type="search" placeholder="Find a topic" autocomplete="off"><div class="menu-topics"></div><p class="menu-empty" role="status" hidden>No matching topics.</p>';
  const primary=menu.querySelector('.menu-primary');
  for(const [title,url] of [['Home','index.html'],['Chat','chat.html'],['Docs','architecture.html'],['Status','status/']]){const a=document.createElement('a');a.textContent=title;a.href=new URL(url,root);primary.append(a);}
  const existing=document.querySelector('.nav nav');
  existing?.querySelectorAll('a').forEach(link=>{if(![...primary.children].some(a=>a.href===link.href))primary.append(link.cloneNode(true));});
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
  fetch(new URL('docs/TOPICS.json',root)).then(response=>{if(!response.ok)throw Error();return response.json();}).then(topics=>{const groups=new Map();for(const topic of topics){let group=groups.get(topic.group);if(!group){group=document.createElement('section');const h=document.createElement('h2');h.textContent=topic.group;group.append(h);groups.set(topic.group,group);list.append(group);}const a=document.createElement('a');a.href=new URL('topics/'+topic.slug+'.html',root);a.textContent=topic.title;a.title=topic.summary;a.dataset.search=(topic.title+' '+topic.group+' '+topic.summary).toLowerCase();group.append(a);}filter();}).catch(()=>{menu.querySelector('.menu-empty').textContent='Topics could not load. Refresh to try again.';menu.querySelector('.menu-empty').hidden=false;});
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
