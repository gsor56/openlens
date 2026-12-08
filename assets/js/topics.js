/* OpenLens topic directory: local filtering, no network requests. */
(() => {
 const input=document.querySelector('#topic-search');
 if(!input)return;
 const rows=[...document.querySelectorAll('[data-topic]')];
 input.addEventListener('input',()=>{
  const words=input.value.toLowerCase().trim().split(/\s+/).filter(Boolean);
  let visible=0;
  for(const row of rows){row.hidden=!words.every(word=>row.dataset.topic.toLowerCase().includes(word));if(!row.hidden)visible++;}
  document.querySelectorAll('.topic-section').forEach(section=>{section.hidden=![...section.querySelectorAll('[data-topic]')].some(row=>!row.hidden);});
  document.querySelector('#topic-count').textContent=visible+' topic'+(visible===1?'':'s');
  document.querySelector('#no-topics').hidden=visible!==0;
 });
})();
