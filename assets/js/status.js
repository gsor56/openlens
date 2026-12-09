/* Public health observations. No credentials or inference requests. */
(() => {
 const find = selector => document.querySelector(selector);
 const root = new URL('../../', document.currentScript.src);
 const observationKey = 'openlens.status.observation.v1';
 const observationTimeout = 65000;
 let samples = [], observation = readObservation(), checked = false, busy = false;
 const date = value => new Date(value).toLocaleString();
 function readObservation() {
  try {
   const saved = JSON.parse(sessionStorage.getItem(observationKey));
   if (['up', 'degraded', 'unknown'].includes(saved?.state) && Number.isSafeInteger(saved.since) && Number.isSafeInteger(saved.lastCheck) && saved.since > 0 && saved.since <= saved.lastCheck) return saved;
  } catch {}
  return null;
 }
 function isFresh(now) {
  return observation && observation.lastCheck <= now && now - observation.lastCheck < observationTimeout;
 }
 function tick() {
  const now = Date.now();
  const fresh = checked && isFresh(now);
  const seconds = fresh ? Math.floor((now - observation.since) / 1000) : 0;
  find('#state-duration').textContent = fresh ? `${Math.floor(seconds / 3600)}h ${Math.floor(seconds % 3600 / 60)}m ${seconds % 60}s` : '—';
  find('#state-since').textContent = fresh ? 'Observed since ' + date(observation.since) : 'Waiting for a fresh observation.';
 }
 async function history() {
  for (const url of ['https://raw.githubusercontent.com/gsor56/openlens/status-data/history.json', new URL('status/history.json', root)]) {
   try {
    const response = await fetch(url, { cache: 'no-store', signal: AbortSignal.timeout(8000) });
    if (!response.ok) continue;
    const data = await response.json();
    if (!Array.isArray(data.samples)) continue;
    samples = data.samples.filter(item => Number.isFinite(Date.parse(item?.at)) && ['up', 'down', 'degraded'].includes(item.state)).sort((a,b) => Date.parse(a.at) - Date.parse(b.at));
    const latest = samples.at(-1);
    find('#recorded-state').textContent = latest ? {up:'Up', down:'Unreachable', degraded:'Degraded'}[latest.state] : 'Unknown';
    find('#recorded-time').textContent = latest ? date(latest.at) : 'No observations yet.';
    find('#history-start').textContent = samples.length ? new Date(samples[0].at).toLocaleDateString() : 'Not yet';
    find('#history-count').textContent = samples.length + (samples.length === 1 ? ' observation' : ' observations');
    const bars = find('#status-bars'), events = find('#status-events');
    bars.replaceChildren(); events.replaceChildren();
    for (const sample of samples.slice(-100)) {
     const bar = document.createElement('span');
     bar.className = 'status-bar ' + sample.state;
     bar.title = date(sample.at) + ' · ' + sample.state;
     bar.setAttribute('aria-label', bar.title); bar.tabIndex = 0; bars.append(bar);
    }
    samples.filter((sample,i) => !i || sample.state !== samples[i-1].state || Date.parse(sample.at)-Date.parse(samples[i-1].at)>900000).slice(-30).reverse().forEach(sample => {
     const row = document.createElement('li'), time = document.createElement('time'), detail = document.createElement('span');
     time.dateTime = sample.at; time.textContent = date(sample.at);
     detail.textContent = {up:'Health check passed', down:'No valid health response from the monitor', degraded:'API reachable; model not ready'}[sample.state];
     row.append(time, detail); events.append(row);
    });
    find('#history-note').textContent = (latest && Date.now()-Date.parse(latest.at)>900000 ? 'Shared monitoring is behind. ' : '') + 'Times mark observations, not exact outage boundaries. Gaps are unknown. Observed duration is not the server process start time.';
    return;
   } catch {}
  }
  find('#history-note').textContent = 'History could not load. Live checks work independently.';
 }
 async function check() {
  if (busy) return;
  busy = true; find('#check-status').disabled = true;
  let next = 'unknown';
  try {
   const response = await fetch(new URL('config.json',root), {cache:'no-store', signal:AbortSignal.timeout(8000)});
   if (!response.ok) throw Error();
   const config = await response.json();
   const endpoints = (config.endpoints?.length ? config.endpoints : [config.endpoint]).map(e => typeof e === 'string' ? e : e?.url).filter(e => {try {return new URL(e).protocol === 'https:';} catch {return false;}});
   const results = await Promise.allSettled(endpoints.map(async url => {
    const result = await fetch(url.replace(/\/+$/,'')+'/health', {cache:'no-store', signal:AbortSignal.timeout(8000)});
    if (!result.ok) throw Error();
    const health = await result.json();
    if (!['ok', 'degraded'].includes(health?.status)) throw Error();
    return health;
   }));
   const responses = results.filter(r => r.status === 'fulfilled').map(r => r.value);
   if (responses.some(r => r.status === 'ok' && r.model_ready !== false)) next = 'up';
   else if (responses.length) next = 'degraded';
  } catch {}
  const now = Date.now();
  const since = observation?.state === next && isFresh(now) ? observation.since : now;
  observation = {state:next, since, lastCheck:now};
  checked = true;
  try { sessionStorage.setItem(observationKey, JSON.stringify(observation)); } catch {}
  find('.status-overview').dataset.state = next;
  find('#health-title').textContent = {up:'Server is up', degraded:'Service is limited', unknown:'Unable to verify'}[next];
  find('#health-detail').textContent = {up:'The API and model passed their health check.', degraded:'The API is reachable, but the model is not ready.', unknown:'This browser could not reach the health endpoint. Network or CORS failures do not prove the server is down.'}[next];
  find('#duration-label').textContent = {up:'Observed up for', degraded:'Observed degraded for', unknown:'Unable to verify for'}[next];
  find('#live-checked').textContent = 'Checked ' + date(now);
  tick(); busy = false; find('#check-status').disabled = false;
 }
 find('#check-status').addEventListener('click', check);
 find('#status-download').addEventListener('click', () => {
  const url = URL.createObjectURL(new Blob([JSON.stringify({samples},null,2)],{type:'application/json'}));
  const link = document.createElement('a'); link.href = url; link.download = 'openlens-status.json'; link.click();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
 });
 document.addEventListener('visibilitychange', () => {if (!document.hidden) {check(); history();}});
 setInterval(tick,1000); setInterval(() => {if (!document.hidden) check();},30000);
 setInterval(() => {if (!document.hidden) history();},60000);
 history(); check();
})();
