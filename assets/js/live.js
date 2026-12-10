(() => {
 'use strict';
 const $=selector=>document.querySelector(selector);
 const presence=window.OpenLensPresence;
 const fmt=seconds=>{
  if(seconds==null)return '—';
  const minutes=Math.floor(seconds/60), hours=Math.floor(minutes/60);
  return hours?`${hours}h ${minutes%60}m`:minutes?`${minutes}m ${seconds%60}s`:`${seconds}s`;
 };
 let attempt=false, snapshotConnected=false, lastData=null;
 function render({data,connected,ping}){
  snapshotConnected=connected;lastData=data;
  const gpu=data?.gpu, router=data?.router;
  $('#live-connection').textContent=connected?'Live feed connected':data?'Last HTTP snapshot · reconnecting':'Waiting for the router';
  $('.live-board').dataset.connected=String(connected);
  $('#human-count').textContent=data?.active_humans??'—';
  for(const key of ['chat','docs','live','home'])$(`#humans-${key}`).textContent=data?.pages?.[key]??'—';
  $('#gpu-card').dataset.state=gpu?.state||'unknown';
  $('#gpu-state').textContent=gpu?.state==='sleeping'&&gpu.wake_available===false?'Not configured':({live:'Live on 2× T4',waking:'Waking GPU',sleeping:'Sleeping'})[gpu?.state]||'Not connected';
  $('#gpu-detail').textContent=gpu?.state==='waking'
   ?`Booting for ${fmt(gpu.boot_elapsed_sec)}. ~${gpu.boot_estimate_sec}s is an estimate, not a deadline.`
   :gpu?.state==='live'?'New 30B requests can use both Tesla T4s.'
    :gpu?.notice||'Fast CPU handles chat when the GPU is unavailable.';
  $('#gpu-model').textContent=gpu?.active_model||'None active';
  $('#gpu-uptime').textContent=fmt(gpu?.uptime_sec);
  $('#gpu-idle').textContent=gpu?.idle_remaining_sec==null?(gpu?.state==='live'?'In use or visitors present':'—'):fmt(gpu.idle_remaining_sec);
  $('#router-state').textContent=router?.status==='ok'?'Router reachable':'Router not verified';
  $('#router-model').textContent=router?.fallback_model||'Qwen3-1.7B';
  $('#router-ready').textContent=router?.fallback_ready===true?'Ready':router?.fallback_ready===false?'Not ready':'Not verified';
  $('#router-ping').textContent=connected&&ping!==null?`${ping} ms`:'—';
  $('#router-uptime').textContent=fmt(router?.uptime_sec);
  $('#wake-auth').hidden=!router?.wake_requires_key;
  $('#wake-gpu').disabled=attempt||!gpu?.wake_available||gpu.state!=='sleeping'||gpu.retry_after_sec>0;
  $('#wake-gpu').textContent=attempt?'Requesting…':gpu?.state==='sleeping'&&gpu.retry_after_sec>0?`Retry in ${fmt(gpu.retry_after_sec)}`:'Wake GPU Now';
 }
 presence.onUpdate(render);
 $('#wake-gpu').addEventListener('click',async()=>{
  attempt=true;
  const feedback=$('#wake-feedback'), key=$('#wake-key');
  $('#wake-gpu').disabled=true;feedback.textContent='Requesting a private Kaggle run…';
  try{
   const result=await presence.wake(key.value.trim());
   feedback.textContent=result.started?'Wake requested. CPU chat still works while Kaggle starts.':'Already running, waking, or cooling down.';
  }catch(error){feedback.textContent=error.message;}
  finally{key.value='';attempt=false;const gpu=lastData?.gpu;$('#wake-gpu').disabled=!gpu?.wake_available||gpu.state!=='sleeping'||gpu.retry_after_sec>0;}
 });
 async function readSnapshot(){
  if(snapshotConnected||document.visibilityState!=='visible')return;
  try{
   const endpoints=await presence.discover();
   for(const endpoint of endpoints){
    const response=await fetch(endpoint+'/api/live/stats',{cache:'no-store',signal:AbortSignal.timeout(4000)}).catch(()=>null);
    if(response?.ok&&!snapshotConnected){render({data:await response.json(),connected:false,ping:null});return;}
   }
  }catch{}
 }
 readSnapshot();setInterval(readSnapshot,15_000);
})();
