(() => {
 'use strict';
 const root=new URL('../../',document.currentScript.src);
 const page=document.body.dataset.page||'home';
 const sessionId=crypto.randomUUID();
 const webdriver=navigator.webdriver===true;
 let discovery, endpoints=[], socket=null, backend='', latest=null, interacted=false;
 let heartbeat, retry, handshake, backoff=1500, choice=0, sentAt=0, ping=null, refreshFailures=0;
 const sanitize=value=>{
  try{
   const url=new URL(typeof value==='string'?value:value?.url);
   if(url.username||url.password||url.search||url.hash||
      !(url.protocol==='https:'||url.protocol==='http:'&&['127.0.0.1','localhost','[::1]'].includes(url.hostname)))return null;
   return url.href.replace(/\/+$/,'');
  }catch{return null;}
 };
 function discover(refresh=false){
  if(discovery&&!refresh)return discovery;
  const pending=fetch(new URL('config.json',root),{cache:'no-store',signal:AbortSignal.timeout(4500)})
   .then(response=>{if(!response.ok)throw Error('Server discovery is unavailable.');return response.json();})
   .then(config=>{
    const candidates=config.endpoints?.length?[...config.endpoints,config.endpoint]:[config.endpoint||config.backend_url||config.url];
    endpoints=[...new Set(candidates.map(sanitize).filter(Boolean))];
    refreshFailures=0;
    return endpoints;
   }).catch(error=>{if(discovery===pending)discovery=null;throw error;});
  discovery=pending;return pending;
 }
 const watchers=new Set();
 function notify(){for(const listener of watchers)listener({data:latest,ping,backend,connected:socket?.readyState===1&&ping!==null});}
 function onUpdate(listener){watchers.add(listener);listener({data:latest,ping,backend,connected:socket?.readyState===1&&ping!==null});return()=>watchers.delete(listener);}
 function send(type='heartbeat'){
  if(socket?.readyState!==1)return false;
  sentAt=performance.now();
  socket.send(JSON.stringify({type,session_id:sessionId,page,visible:document.visibilityState==='visible',webdriver,interacted}));
  return true;
 }
 function schedule(){
  if(retry||document.visibilityState!=='visible')return;
  retry=setTimeout(async()=>{
   retry=null;
   if(++refreshFailures%3===0)await discover(true).catch(()=>{});
   connect();
  },backoff);
  backoff=Math.min(45_000,backoff*2);
 }
 function connect(){
  if(socket)return;
  if(!endpoints.length||document.visibilityState!=='visible')return schedule();
  backend=endpoints[choice%endpoints.length];
  let candidate;
  try{candidate=new WebSocket(backend.replace(/^http/,'ws')+'/ws/presence');}catch{choice++;schedule();return;}
  socket=candidate;
  handshake=setTimeout(()=>candidate.close(),6000);
  candidate.onopen=()=>{
   send('hello');
   heartbeat=setInterval(()=>send(),15_000);
  };
  candidate.onmessage=event=>{
   try{
    const data=JSON.parse(event.data);
    if(data.type==='pong'){
     ping=Math.max(0,Math.round(performance.now()-sentAt));clearTimeout(handshake);backoff=1500;refreshFailures=0;
     notify();
    }else if(data.type==='presence'&&data.gpu&&data.router){latest=data;notify();}
   }catch{}
  };
  candidate.onclose=()=>{
   if(socket!==candidate)return;
   clearInterval(heartbeat);clearTimeout(handshake);socket=null;ping=null;latest=null;choice++;notify();schedule();
  };
 }
 function observe(event){
  if(interacted||webdriver||!event.isTrusted||document.visibilityState!=='visible')return;
  interacted=true;send();
 }
 for(const name of ['pointermove','pointerdown','keydown','touchstart','scroll'])addEventListener(name,observe,{passive:true,capture:true});
 document.addEventListener('visibilitychange',()=>{send();if(document.visibilityState==='visible'){clearTimeout(retry);retry=null;connect();}});
 addEventListener('pagehide',()=>{clearTimeout(retry);retry=null;socket?.close();});
 addEventListener('pageshow',event=>{if(event.persisted)connect();});
 async function control(action,key='',preferred='',model=null){
  const choices=await discover();
  const origin=backend||choices[0];
  if(!origin)throw Error('No shared router is published.');
  if(key&&preferred&&origin!==preferred)throw Error('The key is not for the current shared router.');
  if(!key&&(!interacted||webdriver))throw Error('Interact with this visible page before waking the GPU.');
  const response=await fetch(origin+'/api/gpu/'+action,{method:'POST',headers:{'Content-Type':'application/json',...(key?{Authorization:'Bearer '+key}:{})},
   body:JSON.stringify({session_id:sessionId,...(model?{model}:{})}),signal:AbortSignal.timeout(7000)});
  const data=await response.json();
  if(!response.ok)throw Error(typeof data.detail==='string'?data.detail:'GPU wake returned HTTP '+response.status+'.');
  return data;
 }
 const wake=(key='',preferred='',model=null)=>control('wake',key,preferred,model);
 const stop=(key='',preferred='')=>control('stop',key,preferred);
 window.OpenLensPresence={discover,onUpdate,wake,stop,root};
 discover().then(connect,schedule);
})();
