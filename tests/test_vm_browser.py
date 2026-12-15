from __future__ import annotations
import asyncio
import json
import time
from datetime import datetime, timezone
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from urllib.parse import urlsplit

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = ROOT / 'vm-fixtures'
requests = []
stream_modes = []


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def log_message(self, *args):
        pass

    def _send(self, status, data, content='application/json'):
        body = data if isinstance(data, bytes) else json.dumps(data).encode()
        self.send_response(status)
        self.send_header('Content-Type', content)
        self.send_header('Content-Length', str(len(body)))
        self.send_header('Cache-Control', 'no-store')
        self.end_headers()
        self.wfile.write(body)

    def do_OPTIONS(self):
        self.send_response(204)
        self.send_header('Access-Control-Allow-Origin', '*')
        self.send_header('Access-Control-Allow-Headers', 'X-VM-Owner-Key, Content-Type, Authorization')
        self.send_header('Access-Control-Allow-Methods', 'GET, POST, DELETE, OPTIONS')
        self.end_headers()

    def do_GET(self):
        path = urlsplit(self.path).path
        if path == '/health':
            return self._send(200, {'status': 'ok', 'model_ready': True, 'models': [{'id': 'fast', 'ready': True}]})
        if path == '/api/trending':
            date = datetime.now(timezone.utc).strftime('%b %d')
            return self._send(200, {'geo': 'US', 'fetched_at': time.time(), 'items': [
                {'title': 'fixture trending topic ' + str(index), 'traffic': str(index * 1000) + '+',
                 'published_at': date} for index in range(1, 5)]})
        if path == '/api/vm/status':
            requests.append((self.command, path, dict(self.headers)))
            return self._send(200, {'state': 'Live', 'machine_id': 'machine-fixture', 'name': 'openlens-home',
                                    'desktop_running': True, 'controller': 'agent'})
        if path == '/api/vm/download':
            requests.append((self.command, path, dict(self.headers)))
            return self._send(200, b'PK-fixture', 'application/zip')
        if path.startswith('/stream/'):
            self.send_response(200)
            self.send_header('Content-Type', 'text/event-stream')
            self.send_header('Cache-Control', 'no-store')
            self.end_headers()
            events = [
                {'type': 'workspace', 'kind': 'vm_ready', 'step': 0, 'status': 'ready'},
                {'type': 'workspace', 'kind': 'vm_bash', 'step': 1, 'status': 'running', 'command': 'uname -a'},
            ]
            for event in events:
                self.wfile.write(('data: ' + json.dumps(event) + '\n\n').encode())
                self.wfile.flush()
            time.sleep(2)
            for event in [
                {'type': 'workspace', 'kind': 'vm_bash', 'step': 1, 'status': 'complete', 'output': 'Linux fixture'},
                {'type': 'token', 'content': 'The VM returned Linux fixture.'}, {'type': 'done'},
            ]:
                self.wfile.write(('data: ' + json.dumps(event) + '\n\n').encode())
                self.wfile.flush()
            return
        return super().do_GET()

    def do_POST(self):
        length = int(self.headers.get('Content-Length', '0'))
        body = json.loads(self.rfile.read(length) or b'{}')
        path = urlsplit(self.path).path
        requests.append((self.command, path, dict(self.headers), body))
        if path == '/enqueue':
            if body.get('vm_mode') is not True:
                return self._send(422, {'detail': 'fixture expects an explicit VM task'})
            return self._send(200, {'job_id': 'task-fixture', 'websocket': False, 'event_polling': False})
        if path == '/api/vm/stream':
            stream_modes.append(body.get('viewOnly'))
            return self._send(200, {'url': 'https://desktop.fixture.invalid/session'})
        if path == '/api/vm/desktop':
            action = body.get('action')
            return self._send(200, {'controller': 'human' if action == 'takeover' else 'agent'})
        if path == '/api/vm/stop':
            return self._send(200, {'state': 'Sleeping', 'machine_id': 'machine-fixture',
                                    'name': 'openlens-home', 'desktop_running': False})
        return self._send(404, {'detail': 'unknown fixture route'})


async def main(origin):
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(headless=True)
        page = await browser.new_page(viewport={'width': 1440, 'height': 1000}, device_scale_factor=1)
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        await page.route('https://desktop.fixture.invalid/**',
                         lambda route: route.fulfill(status=200, content_type='text/html',
                             body='<html><body style="margin:0;background:#181c1a;color:#dfe4df;font:14px sans-serif;padding:24px">Desktop fixture</body></html>'))
        await page.add_init_script("localStorage.setItem('openlens.consent.v1',new Date().toISOString());localStorage.setItem('openlens.settings',JSON.stringify({provider:'openlens',endpoint:'" + origin + "',endpointOverride:true,apiKey:'',vmOwnerKey:'fixture-owner-key'}));localStorage.setItem('openlens.model-choice',JSON.stringify('fast'));")
        navigation = await page.goto(origin + '/chat/', wait_until='domcontentloaded')
        await expect(page.locator('.header-tools .nav-toggle')).to_be_visible()
        await expect(page.locator('.sidebar-actions')).to_contain_text('Live status')
        await expect(page.locator('.sidebar-actions')).to_contain_text('Save chat')
        await expect(page.locator('.sidebar-actions')).to_contain_text('Settings')
        await expect(page.locator('#vm-toggle')).to_have_count(0)
        await expect(page.locator('#vm-drawer')).to_be_hidden()
        await expect(page.locator('#vm-open')).to_be_hidden()
        await expect(page.locator('#daily-prompts button')).to_have_count(4)
        await expect(page.locator('.composer-wrap > #daily-topics')).to_be_visible()
        await expect(page.locator('.chat-header + #daily-topics')).to_have_count(0)
        await expect(page.locator('#daily-topics-label, .daily-topics-heading')).to_have_count(0)
        await page.locator('#daily-prompts button').first.click()
        await expect(page.locator('#prompt')).to_have_value('Search the web for the latest on fixture trending topic 1. Explain why it is trending today and cite reliable sources.')
        await expect(page.locator('#web-toggle')).to_be_checked()
        await page.locator('#web-toggle').uncheck()
        classification = await page.evaluate("({use:OpenLensVM.isRequest('Use the VM to check the current directory'),browse:OpenLensVM.isRequest('Browse the browser live for this task'),quoted:OpenLensVM.isRequest('Explain the phrase use the VM'),negative:OpenLensVM.isRequest('Do not use the VM')})")
        assert classification == {'use': True, 'browse': True, 'quoted': False, 'negative': False}, classification
        await page.locator('#prompt').fill('Use the VM to run uname -a and show the result.')
        await page.locator('#send-button').click()
        await expect(page.locator('#daily-topics')).to_be_hidden()
        await expect(page.locator('#vm-frame')).to_be_visible(timeout=10000)
        assert await page.locator('#vm-frame').get_attribute('src') == 'https://desktop.fixture.invalid/session'
        await page.screenshot(path=str(OUT / 'vm-task-desktop.png'), animations='disabled')
        await page.evaluate('OpenLensVM.begin()')
        await expect(page.locator('#vm-takeover')).to_be_enabled()
        await page.locator('#vm-takeover').click()
        await expect(page.locator('#vm-control-label')).to_have_text('You are helping with this task')
        await expect(page.locator('#vm-takeover')).to_have_text('Hand back to OpenLens')
        await page.screenshot(path=str(OUT / 'vm-task-takeover.png'), animations='disabled')
        await page.locator('#vm-takeover').click()
        await expect(page.locator('#vm-control-label')).to_have_text('OpenLens controls the task')
        await expect(page.locator('#vm-frame')).to_be_visible()
        await expect(page.locator('#messages .assistant .message-content')).to_contain_text('Linux fixture', timeout=10000)
        await expect(page.locator('#vm-drawer-start')).to_have_text('Pause workspace')
        await page.locator('#vm-download').click()
        await expect(page.locator('#vm-feedback')).to_contain_text('ready to save', timeout=5000)
        await page.locator('#vm-drawer-start').click()
        await expect(page.locator('#vm-state')).to_have_text('Sleeping')
        await page.set_viewport_size({'width': 390, 'height': 844})
        await page.screenshot(path=str(OUT / 'vm-task-mobile.png'), full_page=True, animations='disabled')
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        vm_requests = [request for request in requests if len(request) > 2 and request[1].startswith('/api/vm/')]
        assert vm_requests and all(request[2].get('X-VM-Owner-Key') == 'fixture-owner-key' for request in vm_requests)
        enqueue = next(request for request in requests if request[1] == '/enqueue')
        assert enqueue[3]['vm_mode'] is True
        assert stream_modes[:2] == [True, False], stream_modes
        assert not errors, errors
        print(json.dumps({'fixture_only': True, 'http_status': navigation.status if navigation else None,
                          'checks': ['actions are labeled in the sidebar while hamburger stays in header',
                                     'VM panel and entry stay hidden until prompt asks to use VM/browser',
                                     'prompt enables authenticated VM mode and initial desktop stream is view-only',
                                     'takeover suspends user-facing agent controls; handback resumes them',
                                     'terminal steps, task file export, and pause render',
                                     'mobile layout has no horizontal overflow'],
                          'screenshots': [str(OUT / 'vm-task-desktop.png'), str(OUT / 'vm-task-takeover.png'),
                                          str(OUT / 'vm-task-mobile.png')], 'page_errors': errors}))
        await browser.close()


if __name__ == '__main__':
    server = ThreadingHTTPServer(('127.0.0.1', 0), Handler)
    Thread(target=server.serve_forever, daemon=True).start()
    try:
        asyncio.run(main(f'http://127.0.0.1:{server.server_port}'))
    finally:
        server.shutdown()
