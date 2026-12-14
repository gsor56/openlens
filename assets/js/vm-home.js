(()=>{
'use strict';
const $=selector=>document.querySelector(selector);
const settings=()=>{try{return JSON.parse(localStorage.getItem('openlens.settings')||'{}');}catch{return {};}};
let state='Sleeping',enabled=false,working=false;
const controls=document.createElement('span');controls.className='vm-controls';
controls.innerHTML='<label class="toggle-pill"><input type="checkbox" id="vm-toggle">VM Home</label><button type="button" id="vm-start">Start VM</button><button type="button" id="vm-open" aria-controls="vm-drawer" aria-expanded="false">Desktop</button><small id="vm-state">Sleeping</small>';
$('.composer-tools .toggles').append(controls);
const owner=document.createElement('label');owner.className='form-field';owner.innerHTML='<span>VM OWNER KEY (OPTIONAL)</span><input id="vm-owner-key" type="password" autocomplete="off" placeholder="Private VM access only"><small>Saved only in this browser. Allows the AI to execute commands in your cloud VM.</small>';
$('#settings-feedback').before(owner);
const drawer=document.createElement('aside');drawer.id='vm-drawer';drawer.className='vm-drawer';drawer.hidden=true;
drawer.setAttribute('aria-label','Live VM Desktop');
drawer.innerHTML='<div class="vm-heading"><strong>Live VM Desktop</strong><button type="button" id="vm-close" aria-label="Close VM desktop">×</button></div><div class="vm-toolbar"><button type="button" id="vm-drawer-start">Start VM</button><label><input type="checkbox" id="vm-takeover"> Take Over</label><span id="vm-control-label">Watch Only</span><button type="button" id="vm-refresh">Refresh desktop</button></div><p id="vm-feedback" role="status">Start your private cloud VM to open its desktop.</p><iframe id="vm-frame" title="Private Linux desktop" referrerpolicy="no-referrer" allow="clipboard-read; clipboard-write" style="border:0" hidden></iframe><img id="vm-shot" alt="Latest VM desktop screenshot" hidden><details class="vm-terminal"><summary>Terminal Log</summary><pre id="vm-terminal-output"></pre></details><button type="button" id="vm-download">Download Workspace</button>';
document.body.append(drawer);
const tell=message=>{$('#vm-feedback').textContent=message;};
function open(){drawer.hidden=false;$('#vm-open').setAttribute('aria-expanded','true');}
function paint(){const live=state==='Live';$('#vm-state').textContent=state;$('#vm-start').textContent=live?'Pause VM':'Start VM';$('#vm-start').disabled=working||state==='Waking';$('#vm-drawer-start').textContent=live?'Pause VM':'Start VM';$('#vm-drawer-start').disabled=working||state==='Waking';}
async function api(path,options={}){
 const config=settings();if(!config.vmOwnerKey)throw Error('Add the VM owner key in Connection settings.');
 if(config.provider&&config.provider!=='openlens')throw Error('VM Home requires the OpenLens connection.');
 const base=(config.endpoint||'').replace(/\/+$/,'');if(!base)throw Error('The shared server is still connecting.');
 const response=await fetch(base+'/api/vm/'+path,{...options,headers:{'Content-Type':'application/json','X-VM-Owner-Key':config.vmOwnerKey,...(config.apiKey?{Authorization:'Bearer '+config.apiKey}:{}),...options.headers},cache:'no-store'});
 if(!response.ok){let error;try{error=await response.json();}catch{}let message=error?.detail||'VM request failed (HTTP '+response.status+').';if(response.headers.get('Retry-After'))message+=' Retry after '+response.headers.get('Retry-After')+' seconds.';throw Error(message);}
 return response;
}
async function stream(){
 const response=await api('stream',{method:'POST',body:JSON.stringify({viewOnly:!$('#vm-takeover').checked})});const data=await response.json();
 const url=new URL(data.url);if(url.protocol!=='https:')throw Error('Insecure desktop link was refused.');
 $('#vm-frame').src=url.href;$('#vm-frame').hidden=false;tell('Your desktop link expires in one hour.');
}
async function refresh(){if(!settings().vmOwnerKey||working)return;try{const data=await (await api('status')).json();state=data.state;paint();}catch(error){tell(error.message);}}
async function toggleVM(){open();working=true;const stopping=state==='Live';state=stopping?state:'Waking';paint();tell(stopping?'Pausing VM…':'Waking your cloud VM…');try{const data=await (await api(stopping?'stop':'start',{method:'POST',body:'{}'})).json();state=data.state;if(stopping){$('#vm-frame').removeAttribute('src');$('#vm-frame').hidden=true;$('#vm-shot').hidden=true;tell('VM paused. Your workspace files are preserved.');}else await stream();}catch(error){tell(error.message);state='Sleeping';}finally{working=false;paint();}}
$('#vm-start').addEventListener('click',toggleVM);$('#vm-drawer-start').addEventListener('click',toggleVM);
$('#vm-toggle').addEventListener('change',()=>{enabled=$('#vm-toggle').checked;if(enabled){open();if(!settings().vmOwnerKey){enabled=false;$('#vm-toggle').checked=false;$('#header-settings').click();tell('Save the VM owner key to enable VM Home.');}else refresh();}});
$('#vm-open').addEventListener('click',()=>{open();refresh();});$('#vm-close').addEventListener('click',()=>{drawer.hidden=true;$('#vm-open').setAttribute('aria-expanded','false');});
$('#vm-refresh').addEventListener('click',()=>stream().catch(error=>tell(error.message)));
$('#vm-takeover').addEventListener('change',async()=>{try{await api('desktop',{method:'POST',body:JSON.stringify({action:$('#vm-takeover').checked?'takeover':'handback'})});await stream();$('#vm-control-label').textContent=$('#vm-takeover').checked?'You control the desktop':'Watch Only';}catch(error){tell(error.message);}});
$('#vm-download').addEventListener('click',async()=>{try{tell('Preparing the workspace archive inside your cloud VM…');const response=await api('download?path='+encodeURIComponent('/data/home/'));const blob=await response.blob();const link=document.createElement('a');link.href=URL.createObjectURL(blob);link.download='openlens-workspace.zip';link.click();setTimeout(()=>URL.revokeObjectURL(link.href),2000);tell('Workspace download ready.');}catch(error){tell(error.message);}});
$('#new-chat').addEventListener('click',()=>{$('#vm-terminal-output').textContent='';$('#vm-shot').removeAttribute('src');$('#vm-shot').hidden=true;});
window.OpenLensVM={enabled:()=>enabled,refresh,event(event){if(!event.kind?.startsWith('vm_'))return;open();if(event.kind==='vm_bash'){const pre=$('#vm-terminal-output');const line=event.chunk||(event.status==='running'?'$ '+event.command+'\n':event.output+'\n');pre.textContent=(pre.textContent+line).slice(-60000);pre.scrollTop=pre.scrollHeight;}if(event.image){$('#vm-shot').src=event.image;$('#vm-shot').hidden=false;}if(event.summary)tell(event.summary);}};
setInterval(()=>{if(!drawer.hidden)refresh();},15000);
})();

