import assert from 'node:assert/strict';
import { readFile } from 'node:fs/promises';
import { runInNewContext } from 'node:vm';
const storeSource = await readFile(new URL('../assets/js/code-project-store.js',import.meta.url),'utf8');
const { validPath, normalizeProject } = await import('data:text/javascript;base64,' + Buffer.from(storeSource).toString('base64'));
for (const path of ['src/app.js','notes/hello world.md','index.html']) assert.equal(validPath(path),true);
for (const path of ['../secret','/root','a/../b','a//b','a\\b','a:bad','a/','a/ .']) assert.equal(validPath(path),false);
const empty = normalizeProject({id:'empty',name:'Empty',files:[],folders:['src'],open:[],active:''});
assert.equal(empty.files.length,0);assert.equal(empty.open.length,0);assert.equal(empty.active,'');
const restored = normalizeProject({id:'p',files:[{path:'a.js',content:'one'},{path:'a.js',content:'two'},{path:'../bad',content:'bad'}],open:['a.js','missing'],active:'a.js'});
assert.equal(restored.files.length,1);assert.equal(restored.open.length,1);
const workerSource = await readFile(new URL('../assets/js/code-search-worker.js',import.meta.url),'utf8');
function search(query,content,options={}) {
  let response;const self={postMessage:value=>{response=value;}};
  runInNewContext(workerSource,{self});
  self.onmessage({data:{id:9,files:[{path:'test.txt',content}],query,...options}});
  return response;
}
let result=search('sample','sample\r\nconst sample = 1;', {wholeWord:true});
assert.equal(result.results[1].line,2);assert.equal(result.results[1].column,7);assert.equal(result.results[1].start,14);
assert.equal(search('a.b','a.b aXb').results.length,1);
assert.equal(search('cat','cats cat Cat',{wholeWord:true,matchCase:true}).results.length,1);
assert.equal(search('(?=a)','aaa',{regex:true}).results.length,3);
assert.ok(search('[','abc',{regex:true}).error);
assert.equal(search('','abc').results.length,0);
assert.equal(search('a','a'.repeat(2000)).truncated,true);
console.log('Editor storage/path checks and search worker checks passed.');
