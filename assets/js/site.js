/* OpenLens - MIT License */
(() => {
 const button = document.querySelector('#motion-toggle');
 let dark = false;
 try { dark = localStorage.getItem('openlens.theme') === 'dark'; } catch {}
 function applyTheme() {
  document.documentElement.dataset.theme = dark ? 'dark' : 'light';
  if (button) {
   button.setAttribute('aria-pressed', String(dark));
   button.setAttribute('aria-label', dark ? 'Switch to light theme' : 'Switch to dark theme');
   button.title = dark ? 'Switch to light theme' : 'Switch to dark theme';
  }
 }
 applyTheme();
 button?.addEventListener('click', () => {
  dark = !dark; applyTheme();
  try { localStorage.setItem('openlens.theme', dark ? 'dark' : 'light'); } catch {}
 });
 const menuButton=document.querySelector('.nav-toggle');
 const nav=document.querySelector('.nav nav');
 if(menuButton&&nav){
  const backdrop=document.createElement('div');backdrop.className='menu-backdrop';backdrop.hidden=true;
  const menu=document.createElement('nav');menu.className='site-menu';menu.id='site-menu';menu.setAttribute('aria-label','More navigation');menu.hidden=true;
  nav.querySelectorAll('a').forEach(a=>menu.append(a.cloneNode(true)));
  document.body.append(backdrop,menu);menuButton.setAttribute('aria-controls',menu.id);
  let open=false;
  function close(){open=false;menu.hidden=true;backdrop.hidden=true;menuButton.setAttribute('aria-expanded','false');menuButton.setAttribute('aria-label','Open menu');}
  menuButton.setAttribute('aria-label','Open menu');
  menuButton.addEventListener('click',()=>{open=!open;menu.hidden=!open;backdrop.hidden=!open;menuButton.setAttribute('aria-expanded',String(open));menuButton.setAttribute('aria-label',open?'Close menu':'Open menu');if(open)menu.querySelector('a')?.focus();});
  backdrop.addEventListener('click',close);menu.querySelectorAll('a').forEach(a=>a.addEventListener('click',close));
  document.addEventListener('keydown',e=>{if(e.key==='Escape'&&open){close();menuButton.focus();}});
 }
 document.querySelector('.copy-command')?.addEventListener('click', async function () {
  try { await navigator.clipboard.writeText(document.querySelector('#install-command').textContent); this.textContent='Copied'; }
  catch { this.textContent='Select text to copy'; }
  setTimeout(() => this.textContent='Copy', 1800);
 });
})();
