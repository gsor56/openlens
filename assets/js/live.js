(() => {
 'use strict';
 const $=selector=>document.querySelector(selector);
 const presence=window.OpenLensPresence;
 let catalog=[],catalogBackend='';
 const fmt=seconds=>{
  if(seconds==null)return '—';
  const minutes=Math.floor(seconds/60), hours=Math.floor(minutes/60);
  return hours?`${hours}h ${minutes%60}m`:minutes?`${minutes}m ${seconds%60}s`:`${seconds}s`;
 };
 let attempt=false, snapshotConnected=false, lastData=null, currentPing=null;
 function render({data,connected,ping,backend}){
  if(backend&&backend!==catalogBackend){
   catalogBackend=backend;
   fetch(backend+'/health',{cache:'no-store',signal:AbortSignal.timeout(5000)}).then(response=>response.ok?response.json():null).then(health=>{
    if(health&&catalogBackend===backend){catalog=(health.models||[]).filter(model=>model.id?.startsWith('nvidia:')&&model.ready&&model.capability==='chat');render({data:lastData,connected:snapshotConnected,ping:currentPing});}
   }).catch(()=>{});
  }
  snapshotConnected=connected;lastData=data;currentPing=ping;
  const gpu=data?.gpu, router=data?.router;
  const connection=$('#live-connection');connection.hidden=connected;
  connection.textContent=connected?'':data?'Reconnecting…':'Connecting…';
  $('.live-board').dataset.connected=String(connected);
  $('#human-count').textContent=data?.active_humans??'—';
  for(const key of ['chat','docs','live','home'])$(`#humans-${key}`).textContent=data?.pages?.[key]??'—';
  $('#gpu-card').dataset.state=gpu?.state||'unknown';
  $('#gpu-state').textContent=window.OpenLensDisplayLabel(gpu?.phase_label||({live:'Live on 2× T4',waking:'Waking GPU',sleeping:'Sleeping'})[gpu?.state]||'—');
  const detail=$('#gpu-detail');
  detail.textContent=window.OpenLensDisplayLabel(gpu?.notice||(gpu?.manual_stop_hold?'GPU paused manually — click Start GPU to resume':''));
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
  const wake=$('#wake-gpu');wake.hidden=!gpu;
  $('#wake-auth').hidden=wake.hidden||!router?.wake_requires_key;
  wake.disabled=attempt||wake.hidden;
  wake.textContent=['QUEUED_ON_KAGGLE','BOOTING','WARMING_UP','LIVE','waking','live'].includes(gpu?.state)?'Stop GPU':'Start GPU';
  let speeds=$('#model-speeds');
  if(!speeds){speeds=document.createElement('section');speeds.id='model-speeds';speeds.className='live-panel';$('#gpu-card').parentElement.append(speeds);}
  speeds.replaceChildren();const title=document.createElement('h2');title.textContent='Generation speeds · last 50 replies';speeds.append(title);
  const models=new Set([gpu?.model_id||'qwen4-35b-a3b','fast',...catalog.map(model=>model.id),...Object.keys(data?.metrics||{})]);
  for(const model of models){const row=document.createElement('p'),metrics=data?.metrics?.[model],name=catalog.find(item=>item.id===model)?.name||({fast:'Fast CPU','qwen4-35b-a3b':'Qwen4 35B','qwen3-30b-a3b':'Qwen3 30B'})[model]||model;row.textContent=name+' · '+(metrics?`${Number(metrics.avg_tok_s).toFixed(1)} tok/s · ${(metrics.median_ttft_ms/1000).toFixed(1)}s TTFT`:'No completions measured yet');speeds.append(row);}
 }
 presence.onUpdate(render);
 $('#wake-gpu').addEventListener('click',async()=>{
  attempt=true;
  const feedback=$('#wake-feedback'), key=$('#wake-key');
  feedback.textContent='';render({data:lastData,connected:snapshotConnected,ping:currentPing});
  try{
   const stopping=['QUEUED_ON_KAGGLE','BOOTING','WARMING_UP','LIVE','waking','live'].includes(lastData?.gpu?.state);
   const result=await (stopping?presence.stop(key.value.trim()):presence.wake(key.value.trim()));
   lastData={...lastData,gpu:result};
   if(!stopping&&!result.started)feedback.textContent='Already running, waking, or cooling down.';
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
