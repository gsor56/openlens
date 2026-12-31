/* Optional language-server bridge for the browser workbench.
 * The editor stays useful offline; a server is only marked ready after a
 * WebSocket handshake and capabilities response. */
export function createLanguageServerService({workspaceId, getFile, getFiles, getEditor, notify} = {}) {
  const definitions = [
    ['typescript','TypeScript / JavaScript',['.ts','.tsx','.js','.jsx'], 'typescript-language-server'],
    ['python','Python',['.py'], 'pyright'],
    ['json','JSON',['.json'], 'vscode-json-languageserver'],
    ['html','HTML',['.html','.htm'], 'vscode-html-languageserver'],
    ['css','CSS',['.css','.scss','.less'], 'vscode-css-languageserver'],
    ['rust','Rust',['.rs'], 'rust-analyzer'],
    ['go','Go',['.go'], 'gopls']
  ];
  const saved = (()=>{try{return JSON.parse(localStorage.getItem('openlens.language-servers.v1')||'{}')}catch{return {}}})();
  const state = new Map(definitions.map(([id,label,extensions,binary])=>[id,{id,label,extensions,binary,enabled:saved[id]?.enabled!==false,status:'unavailable',detail:'Waiting for a compatible server'}]));
  let socket = null, requestId = 0, reconnectTimer = null;
  const emit = () => { try{localStorage.setItem('openlens.language-servers.v1',JSON.stringify(Object.fromEntries([...state].map(([id,s])=>[id,{enabled:s.enabled}]))))}catch{}; listeners.forEach(fn=>fn(api.snapshot())); };
  const listeners = new Set();
  const api = {
    snapshot:()=>[...state.values()].map(item=>({...item})),
    onChange(fn){listeners.add(fn);return()=>listeners.delete(fn)},
    languageFor(path){const ext='.'+(String(path||'').split('.').pop()||'').toLowerCase();return [...state.values()].find(s=>s.extensions.includes(ext))?.id||null},
    setEnabled(id,enabled){const item=state.get(id);if(!item)return false;item.enabled=!!enabled;item.status=item.enabled?'unavailable':'disabled';item.detail=item.enabled?'Waiting for a compatible server':'Disabled in this workspace';emit();return true},
    async connect(url){
      if(!url){state.forEach(item=>{if(item.enabled){item.status='unavailable';item.detail='Set a language-server WebSocket URL in workspace settings'}});emit();return false;}
      try { socket?.close(); socket=new WebSocket(url); socket.onopen=()=>{socket.send(JSON.stringify({type:'initialize',workspaceId:workspaceId||'openlens'}))}; socket.onmessage=event=>{let message;try{message=JSON.parse(event.data)}catch{return} if(message.type==='ready'||message.type==='capabilities'){const ids=message.languages||[...state.keys()];ids.forEach(id=>{const item=state.get(id);if(item&&item.enabled){item.status='ready';item.detail='Connected';}});emit()} if(message.type==='diagnostics') notify?.({type:'diagnostics',items:message.items||[]});}; socket.onerror=()=>{state.forEach(item=>{if(item.enabled){item.status='error';item.detail='Language server connection failed'}});emit()}; socket.onclose=()=>{socket=null;state.forEach(item=>{if(item.enabled&&item.status==='ready'){item.status='unavailable';item.detail='Connection closed'}});emit()}; return true; } catch(error){notify?.({type:'error',message:error.message});return false;}
    },
    restart(){if(socket){socket.close();} clearTimeout(reconnectTimer); reconnectTimer=setTimeout(()=>api.connect(api.url),250);},
    request(method,params){if(!socket||socket.readyState!==WebSocket.OPEN)return Promise.reject(new Error('Language server is offline'));const id=++requestId;socket.send(JSON.stringify({jsonrpc:'2.0',id,method,params}));return Promise.resolve({id})},
    url:'',
    dispose(){clearTimeout(reconnectTimer);socket?.close();listeners.clear()}
  };
  return api;
}
