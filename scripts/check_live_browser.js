async (page) => {
 const reports=[],errors=[];
 const site='https://openlens.cv';
 const output=(process.env.OPENLENS_QA_OUT||'.playwright-mcp')+'/';
 await page.setViewportSize({width:1440,height:1000});
 page.on('pageerror',error=>errors.push(error.message));
 await page.goto(site+'/chat/',{waitUntil:'domcontentloaded'});
 const endpoint=await page.evaluate(async()=>((await(await fetch('/config.json',{cache:'no-store'})).json()).endpoint));
 let current=null;
 page.on('websocket',socket=>{
  if(!socket.url().startsWith(endpoint.replace('https:','wss:')+'/ws/')||socket.url().endsWith('/presence'))return;
  socket.on('framereceived',frame=>{
   if(!current)return;
   let event;try{event=JSON.parse(String(frame.payload));}catch{return;}
   if(event.type==='token'&&event.content){current.response+=event.content;current.first_text_ms??=Date.now()-current.started;}
   if(event.type==='metrics')current.metrics.push(event);
   if(event.type==='error')current.error=event.message;
   if(event.phase==='model_route')current.route=event;
   if(event.type==='done'){current.done=true;current.wall_ms=Date.now()-current.started;}
  });
 });
 if(await page.locator('#launch-dismiss').isVisible())await page.locator('#launch-dismiss').click();
 await page.locator('#new-chat').click();
 await page.locator('#model-preset').waitFor({state:'visible',timeout:45000});
 for(const model of [{id:'fast',name:'Fast CPU',file:'fast'},{id:'nvidia:minimaxai/minimax-m3.1-flash',name:'MiniMax M3.1 Flash',file:'hosted'}]){
  await page.locator('#model-preset').click();
  await page.locator('#model-search').fill(model.name);
  await page.locator('[data-model="'+model.id+'"]').click();
  if(await page.locator('#auto-toggle').isVisible())await page.locator('#auto-toggle').uncheck();
  await page.locator('#web-toggle').uncheck();
  await page.locator('#research-toggle').uncheck();
  await page.locator('#prompt').fill('In three short numbered lines, explain why OpenLens keeps GPU inference in the cloud. Mention local storage, GPU capacity, and fallback reliability.');
  current={model_id:model.id,response:'',metrics:[],live_pills:[],started:Date.now(),done:false};
  const report=current;reports.push(report);
  await page.locator('#send-button').click();
  const deadline=Date.now()+180000;
  while(!report.done&&!report.error&&Date.now()<deadline){
   await page.waitForTimeout(250);
   const pill=page.locator('.assistant .telemetry-pill[data-final="false"]').last();
   if(await pill.count()){
    const text=await pill.innerText();
    if(text&&report.live_pills.at(-1)!==text)report.live_pills.push(text);
    if(text&&!report.streaming_screenshot){
     await pill.scrollIntoViewIfNeeded();
     report.streaming_screenshot=output+'duplicate-'+model.file+'-streaming.png';
     await page.screenshot({path:report.streaming_screenshot,fullPage:true});
    }
   }
  }
  if(!report.done||report.error)throw new Error('Real chat failed: '+JSON.stringify(report));
  const final=report.metrics.at(-1);
  if(!final?.final||final.model_id!==model.id||!report.response)throw new Error('Missing exact-route final telemetry');
  if(!report.live_pills.length)throw new Error('No live telemetry rendered during the real reply');
  await page.locator('#send-button[aria-label="Send message"]').waitFor({state:'visible',timeout:10000});
  report.pill=await page.locator('.telemetry-pill[title="Final generation metrics"]').last().innerText();
  report.live_updates=report.metrics.filter(metric=>!metric.final).length;
  await page.locator('.assistant').last().scrollIntoViewIfNeeded();
  await page.locator('.telemetry-pill[title="Final generation metrics"]').last().scrollIntoViewIfNeeded();
  report.screenshot=output+'duplicate-'+model.file+'-desktop.png';
  await page.screenshot({path:report.screenshot,fullPage:true});
 }
 current=null;
 await page.goto(site+'/live/',{waitUntil:'domcontentloaded'});
 await page.locator('#model-speeds').waitFor({state:'visible',timeout:45000});
 await page.mouse.move(450,350);
 await page.mouse.click(450,350);
 await page.waitForTimeout(7000);
 const stats=await page.evaluate(async endpoint=>(await(await fetch(endpoint+'/api/live/stats')).json()),endpoint);
 const live={webdriver:await page.evaluate(()=>navigator.webdriver),human_count:await page.locator('#human-count').innerText(),stats,table:await page.locator('#model-speeds').innerText(),button:await page.locator('#wake-gpu').innerText(),phase:await page.locator('#gpu-state').innerText(),screenshot:output+'duplicate-live-desktop.png'};
 await page.screenshot({path:live.screenshot,fullPage:true});
 const overflow=await page.evaluate(()=>document.documentElement.scrollWidth>innerWidth);
 if(errors.length||overflow)throw new Error('Public page errors or horizontal overflow: '+JSON.stringify(errors));
 const result={site,endpoint,reports,live,overflow,page_errors:errors};
 await page.evaluate(result=>{window.openlensLiveVerification=result;},result);
 return {site,endpoint,reports:reports.map(({metrics,...report})=>({...report,final_metrics:metrics.at(-1)})),live,overflow,page_errors:errors};
}
