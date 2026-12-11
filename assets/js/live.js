(() => {
 'use strict';
 const $=selector=>document.querySelector(selector);
 const presence=window.OpenLensPresence;
 const fmt=seconds=>{
  if(seconds==null)return '—';
  const minutes=Math.floor(seconds/60), hours=Math.floor(minutes/60);
  return hours?`${hours}h ${minutes%60}m`:minutes?`${minutes}m ${seconds%60}s`:`${seconds}s`;
 };
 let attempt=false, snapshotConnected=false, lastData=null, currentPing=null;
 function render({data,connected,ping}){
  snapshotConnected=connected;lastData=data;currentPing=ping;
  const gpu=data?.gpu, router=data?.router;
  const connection=$('#live-connection');connection.hidden=connected;
  connection.textContent=connected?'':data?'Reconnecting…':'Connecting…';
  $('.live-board').dataset.connected=String(connected);
  $('#human-count').textContent=data?.active_humans??'—';
  for(const key of ['chat','docs','live','home'])$(`#humans-${key}`).textContent=data?.pages?.[key]??'—';
  $('#gpu-card').dataset.state=gpu?.state||'unknown';
  $('#gpu-state').textContent=gpu?.state==='sleeping'&&gpu.wake_available===false?'Not configured':({live:'Live on 2× T4',waking:'Waking GPU',sleeping:'Sleeping'})[gpu?.state]||'—';
  const detail=$('#gpu-detail');
  detail.textContent=gpu?.state==='waking'?`${fmt(gpu.boot_elapsed_sec)} elapsed · ~${gpu.boot_estimate_sec}s estimated`:gpu?.notice||'';
  detail.hidden=!detail.textContent;
  $('#gpu-model').textContent=gpu?.active_model||'—';
  for(const [id,node] of [['qwen4-35b-a3b','#live-qwen4'],['qwen3-30b-a3b','#live-qwen3']]){
   const state=gpu?.presets?.[id]?.state;
   $(node).textContent=({live:'Live',waking:'Waking',sleeping:'Sleeping',pending:'Pending'})[state]||(gpu?'Pending':'—');
  }
  $('#gpu-uptime').textContent=fmt(gpu?.uptime_sec);
  $('#gpu-idle').textContent=gpu?.idle_remaining_sec==null?(gpu?.state==='live'?'In use or visitors present':'—'):fmt(gpu.idle_remaining_sec);
  $('#router-state').textContent=router?.status==='ok'?'Online':'—';
  $('#router-model').textContent=router?.fallback_model||'Qwen3-1.7B';
  $('#router-ready').textContent=router?.fallback_ready===true?'Ready':router?.fallback_ready===false?'Not ready':'Not verified';
  $('#router-ping').textContent=connected&&ping!==null?`${ping} ms`:'—';
  $('#router-uptime').textContent=fmt(router?.uptime_sec);
  const wake=$('#wake-gpu');wake.hidden=!gpu?.wake_available||gpu.state!=='sleeping';
  $('#wake-auth').hidden=wake.hidden||!router?.wake_requires_key;
  wake.disabled=attempt||wake.hidden||gpu.retry_after_sec>0;
  wake.textContent=attempt?'Requesting…':gpu?.state==='sleeping'&&gpu.retry_after_sec>0?`Retry in ${fmt(gpu.retry_after_sec)}`:'Wake GPU Now';
 }
 presence.onUpdate(render);
 $('#wake-gpu').addEventListener('click',async()=>{
  attempt=true;
  const feedback=$('#wake-feedback'), key=$('#wake-key');
  feedback.textContent='';render({data:lastData,connected:snapshotConnected,ping:currentPing});
  try{
   const result=await presence.wake(key.value.trim());
   if(!result.started)feedback.textContent='Already running, waking, or cooling down.';
  }catch(error){feedback.textContent=error.message;}
  finally{key.value='';attempt=false;render({data:lastData,connected:snapshotConnected,ping:currentPing});}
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
  if(!snapshotConnected&&!lastData)$('#live-connection').textContent='Router unavailable';
 }
 readSnapshot();setInterval(readSnapshot,15_000);
})();
