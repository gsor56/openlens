from __future__ import annotations
import asyncio
import json
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit
from playwright.async_api import async_playwright, expect

ROOT=Path(__file__).resolve().parents[1]
OUT=ROOT/'vm-fixtures'
requests=[]
class Handler(SimpleHTTPRequestHandler):
 def __init__(self,*args,**kwargs): super().__init__(*args,directory=str(ROOT),**kwargs)
 def log_message(self,*args): pass
 def _send(self,status,data,content='application/json'):
  body=data if isinstance(data,bytes) else json.dumps(data).encode()
  self.send_response(status);self.send_header('Content-Type',content);self.send_header('Content-Length',str(len(body)));self.send_header('Cache-Control','no-store');self.end_headers();self.wfile.write(body)
 def do_OPTIONS(self):
  self.send_response(204);self.send_header('Access-Control-Allow-Origin','*');self.send_header('Access-Control-Allow-Headers','X-VM-Owner-Key, Content-Type, Authorization');self.send_header('Access-Control-Allow-Methods','GET, POST, DELETE, OPTIONS');self.end_headers()
 def do_GET(self):
  path=urlsplit(self.path).path
  if path=='/health': return self._send(200,{'status':'ok','model_ready':True,'models':[]})
  if path=='/api/vm/status': requests.append((self.command,path,dict(self.headers)));return self._send(200,{'state':'Sleeping','machine_id':None,'name':'openlens-home','desktop_running':False})
  if path=='/api/vm/download': requests.append((self.command,path,dict(self.headers)));return self._send(200,b'PK-fixture','application/zip')
  return super().do_GET()
 def do_POST(self):
  length=int(self.headers.get('Content-Length','0'));body=json.loads(self.rfile.read(length) or b'{}');path=urlsplit(self.path).path
  requests.append((self.command,path,dict(self.headers),body))
  if path=='/api/vm/start': return self._send(200,{'state':'Live','machine_id':'machine-fixture','name':'openlens-home','desktop_running':True})
  if path=='/api/vm/stop': return self._send(200,{'state':'Sleeping','machine_id':'machine-fixture','name':'openlens-home','desktop_running':False})
  if path=='/api/vm/stream': return self._send(200,{'url':'https://desktop.fixture.invalid/desktop/machine-fixture#token=fixture','expiresAt':'2026-12-15T00:00:00Z'})
  if path=='/api/vm/desktop': return self._send(200,{'controller':'human' if body.get('action')=='takeover' else 'agent'})
  return self._send(404,{'detail':'unknown fixture route'})

async def main(origin):
 OUT.mkdir(parents=True,exist_ok=True)
 async with async_playwright() as p:
  browser=await p.chromium.launch(headless=True)
  page=await browser.new_page(viewport={'width':1440,'height':1000},device_scale_factor=1)
  errors=[];page.on('pageerror',lambda error:errors.append(str(error)))
  await page.route('https://desktop.fixture.invalid/**',lambda route:route.fulfill(status=200,content_type='text/html',body='<html><body>Desktop fixture</body></html>'))
  await page.add_init_script("localStorage.setItem('openlens.consent.v1',new Date().toISOString());localStorage.setItem('openlens.settings',JSON.stringify({provider:'openlens',endpoint:'"+origin+"',endpointOverride:true,apiKey:'',vmOwnerKey:'fixture-owner-key'}));")
  navigation=await page.goto(origin+'/chat/',wait_until='domcontentloaded');await page.wait_for_timeout(1200)
  if not await page.locator('#vm-toggle').count():
   raise AssertionError(json.dumps({'url':page.url,'status':navigation.status if navigation else None,'title':await page.title(),'body':(await page.locator('body').inner_text())[:1000],'errors':errors}))
  toggle=page.locator('#vm-toggle');await expect(toggle).to_be_visible()
  await page.locator('#header-settings').click();owner=page.locator('#vm-owner-key');await expect(owner).to_have_value('fixture-owner-key')
  await page.locator('[data-close="settings-modal"]').click()
  await page.locator('#vm-open').click();await expect(page.locator('#vm-drawer')).to_be_visible()
  await page.locator('#vm-drawer-start').click();await expect(page.locator('#vm-frame')).to_be_visible(timeout=5000)
  assert await page.locator('#vm-state').inner_text()=='Live'
  await page.screenshot(path=str(OUT/'vm-home-desktop.png'),full_page=True,animations='disabled')
  await page.locator('#vm-takeover').check();await expect(page.locator('#vm-control-label')).to_have_text('You control the desktop')
  await page.locator('#vm-download').click();await expect(page.locator('#vm-feedback')).to_contain_text('download ready',timeout=5000)
  await page.locator('#vm-drawer-start').click();await expect(page.locator('#vm-state')).to_have_text('Sleeping')
  await page.set_viewport_size({'width':390,'height':844});await page.screenshot(path=str(OUT/'vm-home-mobile.png'),full_page=True,animations='disabled')
  assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
  assert all(headers.get('X-VM-Owner-Key')=='fixture-owner-key' for _,path,headers,*_ in requests if path.startswith('/api/vm/'))
  assert not any('fixture-owner-key' in str(item[1]) for item in requests)
  assert not errors,errors
  print(json.dumps({'checks':['VM owner key loads from browser localStorage settings','VM Home toggle and desktop drawer render','Start opens iframe and sets Live state','Take Over updates desktop ownership','workspace download uses owner header','Pause transitions to Sleeping','mobile drawer has no horizontal overflow'],'requests':len(requests),'screenshots':[str(OUT/'vm-home-desktop.png'),str(OUT/'vm-home-mobile.png')],'page_errors':errors}))
  await browser.close()
if __name__=='__main__':
 server=ThreadingHTTPServer(('127.0.0.1',0),Handler);Thread(target=server.serve_forever,daemon=True).start()
 try: asyncio.run(main(f'http://127.0.0.1:{server.server_port}'))
 finally: server.shutdown()

