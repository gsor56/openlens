"""Frontend navigation/motion QA. Mock API only; no live inference."""
import asyncio, json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread
from playwright.async_api import async_playwright, expect
ROOT=Path(__file__).resolve().parents[1]


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


async def check_status(page, origin):
    endpoint = 'https://status-qa.invalid'
    invalid_endpoint = 'https://invalid-status-qa.invalid'
    headers = {'Access-Control-Allow-Origin': origin}
    samples = [{'at': '2026-12-09T06:55:00Z', 'state': 'up'}, {'at': '2026-12-09T07:00:00Z', 'state': 'down'}]
    payload = {'status': 'ok', 'model_ready': True}

    async def health(route):
        if payload is None:
            await route.abort()
        else:
            await route.fulfill(json=payload, headers=headers)

    await page.route(origin + '/config.json', lambda route: route.fulfill(json={'endpoints': [invalid_endpoint, endpoint]}))
    await page.route(endpoint + '/health', health)
    await page.route(invalid_endpoint + '/health', lambda route: route.fulfill(json={'other': 'service'}, headers=headers))
    await page.route('https://raw.githubusercontent.com/gsor56/openlens/status-data/history.json', lambda route: route.fulfill(status=404, headers=headers))
    await page.route(origin + '/status/history.json', lambda route: route.fulfill(json={'samples': samples}))
    await page.set_viewport_size({'width': 390, 'height': 844})
    await page.goto(origin + '/status/')
    heading = page.locator('#health-title')
    refresh = page.get_by_role('button', name='Check now')
    await expect(heading).to_have_text('Server is up')
    await expect(page.locator('#recorded-state')).to_have_text('Unreachable')
    await expect(page.locator('.status-bar')).to_have_count(2)
    await expect(page.locator('#status-events li')).to_have_count(2)
    assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    await page.set_viewport_size({'width': 1440, 'height': 900})
    await page.screenshot(path=str(ROOT/'docs/screenshots/status-desktop.png'), animations='disabled')

    observed_since = page.locator('#state-since')
    original = await observed_since.inner_text()
    await expect(page.locator('#state-duration')).not_to_have_text('0h 0m 0s')
    await page.reload()
    await expect(heading).to_have_text('Server is up')
    await expect(observed_since).to_have_text(original)

    stale = await page.evaluate('''() => {
        const now = Date.now();
        const since = now - 120000;
        sessionStorage.setItem('openlens.status.observation.v1', JSON.stringify({state: 'up', since, lastCheck: now - 70000}));
        return 'Observed since ' + new Date(since).toLocaleString();
    }''')
    await page.reload()
    await expect(heading).to_have_text('Server is up')
    await expect(observed_since).to_contain_text('Observed since ')
    await expect(observed_since).not_to_have_text(stale)

    payload = {'status': 'degraded', 'model_ready': False}
    await refresh.click()
    await expect(heading).to_have_text('Service is limited')
    payload = None
    await refresh.click()
    await expect(heading).to_have_text('Unable to verify')
    await expect(page.locator('#health-detail')).to_contain_text('do not prove the server is down')
    async with page.expect_download() as download:
        await page.get_by_role('button', name='Download observations').click()
    path = await (await download.value).path()
    assert json.loads(path.read_text(encoding='utf-8'))['samples'] == samples


async def check_chat_discovery(browser, origin):
    primary = 'https://shared-chat-qa.invalid'
    backup = 'https://backup-chat-qa.invalid'
    rotated = 'https://rotated-chat-qa.invalid'
    custom = 'https://custom-chat-qa.invalid'
    endpoints = [backup, primary]
    health = {primary: (200, {'status': 'ok', 'queue_size': 0}),
              backup: (200, {'status': 'ok', 'queue_size': 2}),
              rotated: (200, {'status': 'ok'}), custom: (503, {})}
    config_requests = []
    errors = []
    context = await browser.new_context()
    try:
        await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa')")
        page = await context.new_page()
        page.on('pageerror', lambda error: errors.append(str(error)))

        async def config(route):
            config_requests.append(route.request.url)
            await route.fulfill(json={'endpoints': endpoints})

        async def probe(route):
            status, payload = health[route.request.url.removesuffix('/health')]
            await route.fulfill(status=status, json=payload, headers={'Access-Control-Allow-Origin': origin})

        async def focus(endpoint):
            async with page.expect_response(endpoint + '/health'):
                await page.evaluate("window.dispatchEvent(new Event('focus'))")

        async def endpoint_is(endpoint):
            await page.wait_for_function("url => JSON.parse(localStorage.getItem('openlens.settings'))?.endpoint === url", arg=endpoint)

        await page.route(origin + '/config.json', config)
        for endpoint in health:
            await page.route(endpoint + '/health', probe)
        await page.goto(origin + '/chat.html')
        await endpoint_is(primary)
        assert len(config_requests) == 1
        health[primary] = (200, {'status': 'ok', 'heavy_load': True, 'queue_size': 1})
        await focus(primary)
        await expect(page.locator('#connection-label')).to_have_text('Busy: 1 queued')
        health[primary] = (200, {'status': 'degraded'})
        await focus(primary)
        await expect(page.locator('#connection-label')).to_have_text('Backend initializing')
        assert len(config_requests) == 1
        endpoints[:] = [rotated]
        health[primary] = (503, {})
        await focus(primary)
        await endpoint_is(rotated)
        assert len(config_requests) == 2
        await page.locator('#header-settings').click()
        await page.locator('#endpoint').fill(custom)
        await page.locator('#settings-form button[type=submit]').click()
        await expect(page.locator('#connection-label')).to_have_text('Server unavailable')
        await endpoint_is(custom)
        assert len(config_requests) == 2 and not errors, (config_requests, errors)
    finally:
        await context.close()


async def check_socket_chat(browser, origin):
    endpoint = 'https://chat-socket.trycloudflare.com'
    context = await browser.new_context()
    await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa')")
    page = await context.new_page()
    connections = asyncio.Queue()
    fallback = []
    seen = []

    async def api(route):
        path = route.request.url.removeprefix(endpoint)
        if path == '/health':
            payload = {'status': 'ok'}
        elif path == '/enqueue':
            payload = {'job_id': 'socket-qa', 'websocket': True, 'event_polling': True}
        elif path == '/events/socket-qa':
            fallback.append(path)
            payload = {'events': [{'type': 'token', 'content': 'Fallback answer'}, {'type': 'done'}], 'closed': True}
        else:
            raise AssertionError(path)
        await route.fulfill(json=payload, headers={'Access-Control-Allow-Origin': origin})

    async def socket(ws):
        def frame(raw):
            message = json.loads(raw)
            seen.append(message['type'])
            if message['type'] == 'auth':
                ws.send(json.dumps({'type': 'ready'}))
            elif message['type'] == 'start':
                connections.put_nowait(ws)
        if seen:
            await ws.close()
        else:
            ws.on_message(frame)

    try:
        await page.route(origin + '/config.json', lambda route: route.fulfill(json={'endpoint': endpoint}))
        await page.route(endpoint + '/**', api)
        await page.route_web_socket('wss://chat-socket.trycloudflare.com/ws/socket-qa', socket)
        await page.goto(origin + '/chat.html')
        await page.wait_for_function("document.querySelector('#connection-status').hidden")
        await page.locator('#prompt').fill('Which item is on the page?')
        await page.get_by_role('button', name='Send message').click()
        ws = await asyncio.wait_for(connections.get(), timeout=5)
        for event in ({'type': 'status', 'message': 'Reading'}, {'type': 'token', 'content': 'Lunar garden [Source 1]'}):
            ws.send(json.dumps(event))
        content = page.locator('.message.assistant:last-child .message-content')
        await expect(content).to_have_text('Lunar garden')
        await content.evaluate('(element) => { window.liveMessage = element; }')
        ws.send(json.dumps({'type': 'token', 'content': ' is on the list. Literal `[Source 1]`.'}))
        await expect(content).to_contain_text('is on the list.')
        assert await content.evaluate('(element) => element === window.liveMessage')
        ws.send(json.dumps({'type': 'token', 'content': '\n\n## Metrics\n\n- Per model\n\n| Metric | Value |\n| --- | --- |\n| Speed | 4.7 |\n'}))
        heading = content.get_by_role('heading', name='Metrics')
        await expect(heading).to_be_visible()
        await heading.evaluate('(element) => { window.liveHeading = element; }')
        await expect(content.locator('ul li')).to_have_text('Per model')
        await expect(content.locator('table td')).to_have_text(['Speed', '4.7'])
        ws.send(json.dumps({'type': 'token', 'content': '| Threads | 1 |\n\n```python\ndef square(value):\n    return value**2\n'}))
        await expect(content.locator('table td')).to_have_text(['Speed', '4.7', 'Threads', '1'])
        await expect(content.locator('pre code')).to_contain_text('def square(value):')
        await expect(content.locator('pre code .hljs-keyword').first).to_have_text('def')
        await expect(page.get_by_role('button', name='Stop response')).to_be_visible()
        assert await heading.evaluate('(element) => element === window.liveHeading')
        ws.send(json.dumps({'type': 'token', 'content': '```\n\n<script>window.unsafeMarkdown = true</script>'}))
        ws.send(json.dumps({'type': 'sources', 'sources': [{'index': 1, 'url': 'https://example.org/trends', 'title': 'Trend rankings'}]}))
        ws.send(json.dumps({'type': 'done'}))
        await expect(page.get_by_role('button', name='Send message')).to_be_visible()
        await expect(page.get_by_role('link', name='Trend rankings')).to_have_attribute('href', 'https://example.org/trends')
        await expect(content.locator('p code')).to_have_text('[Source 1]')
        await expect(content.locator('script')).to_have_count(0)
        assert not await page.evaluate('Boolean(window.unsafeMarkdown)')
        assert not fallback and seen == ['auth', 'start']
        await page.locator('#prompt').fill('Test fallback')
        await page.get_by_role('button', name='Send message').click()
        await expect(content).to_have_text('Fallback answer')
        assert len(fallback) == 1
    finally:
        await context.close()


async def check_research_controls(browser, origin):
    endpoint = 'https://research-fixture.trycloudflare.com'
    commands = []
    captured = []
    events = asyncio.Queue()
    target = {'key': 'T2', 'kind': 'page', 'label': 'Resource budget', 'location': 'https://example.org/resources'}
    context = await browser.new_context(viewport={'width': 390, 'height': 844})
    await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa')")
    page = await context.new_page()

    async def api(route):
        path = route.request.url.removeprefix(endpoint)
        cors = {'Access-Control-Allow-Origin': origin}
        if path == '/health':
            payload = {'status': 'ok', 'max_conversation_messages': 2}
        elif path == '/enqueue':
            captured.append(route.request.post_data_json)
            for event in [{'type': 'control', 'state': 'running'},
                          {'type': 'status', 'phase': 'agent', 'step': 1, 'message': 'Opening resource docs…'},
                          {'type': 'workspace', 'kind': 'links', 'title': 'Discovered', 'targets': [target]},
                          {'type': 'thinking', 'phase': 'planning', 'step': 1, 'content': 'Check the published '},
                          {'type': 'thinking', 'phase': 'planning', 'step': 1, 'content': 'resource figures.'}]:
                events.put_nowait(event)
            payload = {'job_id': 'research-qa', 'agent_mode': True, 'event_polling': True}
        elif path == '/events/research-qa':
            event = await events.get()
            payload = {'events': [event], 'closed': event['type'] == 'done'}
        elif path == '/jobs/research-qa/control':
            command = route.request.post_data_json
            commands.append(command)
            if command['action'] == 'pause':
                events.put_nowait({'type': 'control', 'state': 'paused'})
            elif command['action'] == 'read':
                events.put_nowait({'type': 'workspace', 'kind': 'page', 'title': 'Resource budget',
                                   'url': target['location'], 'text': '4 GB RAM', 'opened': 'T2'})
                events.put_nowait({'type': 'control', 'state': 'paused'})
            elif command['action'] == 'resume':
                events.put_nowait({'type': 'control', 'state': 'running'})
            elif command['action'] == 'finish':
                events.put_nowait({'type': 'token', 'content': 'The host has 4 GB RAM [Source 1].'})
                events.put_nowait({'type': 'sources', 'sources': [{'url': target['location'], 'index': 1, 'title': 'Resource budget'}]})
                events.put_nowait({'type': 'done'})
            payload = {'accepted': True}
        else:
            await route.fulfill(status=404, headers=cors)
            return
        await route.fulfill(json=payload, headers=cors)

    try:
        await page.route(origin + '/config.json', lambda route: route.fulfill(json={'endpoint': endpoint}))
        await page.route(endpoint + '/**', api)
        await page.goto(origin + '/chat.html')
        await page.wait_for_function("url => JSON.parse(localStorage.getItem('openlens.settings'))?.endpoint === url", arg=endpoint)
        await expect(page.locator('#connection-status')).to_be_hidden()
        await page.locator('#deep-toggle').check()
        await page.locator('#research-toggle').check()
        await page.locator('#prompt').fill('Check the system resource budget')
        await page.locator('#send-button').click()
        await expect(page.get_by_role('heading', name='Agent Activity')).to_be_visible()
        await expect(page.locator('#research-think-text')).to_have_text('Check the published resource figures.')
        await expect(page.locator('.research-notes summary')).to_have_text('Thought process')
        assert await page.locator('.research-notes').get_attribute('open') is None
        await page.locator('#research-pause').click()
        await page.locator('#research-instruction').fill('Prioritize the RAM limit.')
        await page.locator('#research-steer').click()
        await page.locator('#research-target').select_option('T2')
        await page.locator('#research-read').click()
        await expect(page.locator('#research-preview-text')).to_have_text('4 GB RAM')
        await page.locator('#research-resume').click()
        await expect(page.locator('#research-feedback')).to_have_text('The agent is researching.')
        await page.locator('#research-finish').click()
        await expect(page.locator('.source-chip')).to_have_attribute('href', target['location'])
        await expect(page.locator('.conversation-limit')).to_contain_text('2-message limit')
        await expect(page.locator('#send-button')).to_be_disabled()
        assert [command['action'] for command in commands] == ['pause', 'steer', 'read', 'resume', 'finish'], commands
        assert commands[1]['instruction'] == 'Prioritize the RAM limit.' and captured[0]['conversation_messages'] == 1
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        await page.locator('#research-close').click()
        await page.get_by_role('button', name='Start a new conversation').click()
        await expect(page.locator('.conversation-limit')).to_be_hidden()
    finally:
        await context.close()


async def check_model_switcher(browser, origin):
    context = await browser.new_context(viewport={'width': 390, 'height': 844})
    await context.add_init_script("localStorage.setItem('openlens.consent.v1','accepted')")
    page = await context.new_page()
    endpoint = 'https://model-fixture.invalid'
    headers = {'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
               'Access-Control-Allow-Headers': 'content-type'}
    occupied = True
    transitions = []

    async def mock(route):
        if route.request.method == 'OPTIONS':
            return await route.fulfill(status=204, headers=headers)
        if route.request.url.endswith('/health'):
            payload = {'status': 'ok', 'model_id': 'fast', 'model_ready': True,
                       'model_switch_available': True, 'active_jobs': int(occupied),
                       'models': [{'id': 'fast', 'enabled': True, 'installed': True},
                                  {'id': 'smart', 'enabled': False, 'installed': True, 'admin_only': True}]}
            return await route.fulfill(json=payload, headers=headers)
        if route.request.url.endswith('/models/switch'):
            transitions.append(route.request.post_data_json['model'])
            return await route.fulfill(status=403, headers=headers)
        await route.fulfill(status=404, headers=headers)

    try:
        await page.route(origin + '/config.json', lambda route: route.fulfill(json={'endpoint': endpoint}))
        await page.route(endpoint + '/**', mock)
        await page.goto(origin + '/chat.html')
        model = page.locator('#composer #model-preset')
        menu = page.get_by_role('menu', name='Available models')
        everyday = menu.get_by_role('menuitemradio', name='Everyday help', exact=False)
        deeper = menu.get_by_role('menuitemradio', name='Deeper analysis', exact=False)
        await expect(model).to_have_text('Fast')
        await expect(model).to_be_disabled()
        occupied = False
        await expect(model).to_be_enabled(timeout=7000)
        await model.press('ArrowDown')
        await expect(everyday).to_be_focused()
        await expect(everyday).to_have_attribute('aria-checked', 'true')
        await page.keyboard.press('ArrowDown')
        await expect(everyday).to_be_focused()
        await expect(deeper).to_be_disabled()
        await expect(deeper).to_contain_text('Disabled by admin')
        await deeper.evaluate('(button) => button.click()')
        popup, composer = await menu.bounding_box(), await page.locator('#composer').bounding_box()
        assert popup['y'] + popup['height'] <= composer['y']
        await page.keyboard.press('Escape')
        await expect(menu).to_be_hidden()
        await expect(model).to_be_focused()
        await model.click()
        await page.locator('#prompt').click()
        await expect(menu).to_be_hidden()
        assert transitions == []
        await expect(page.locator('#send-button')).to_be_enabled()
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    finally:
        await context.close()


async def main(origin):
 async with async_playwright() as p:
  browser=await p.chromium.launch()
  context=await browser.new_context(viewport={'width':1440,'height':900})
  await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa');localStorage.setItem('openlens.settings',JSON.stringify({provider:'openlens',endpoint:'https://ui-qa.invalid',endpointOverride:true}));")
  gate=asyncio.Event();deleted=[];errors=[]
  async def mock(route):
   url=route.request.url
   if '/health' in url: await route.fulfill(json={'status':'ok','queue_size':0})
   elif '/enqueue' in url: await route.fulfill(json={'job_id':'motion-qa','position':1})
   elif '/stream/' in url:
    await gate.wait()
    await route.fulfill(content_type='text/event-stream',body='data: {"type":"token","content":"Fixture answer"}\n\ndata: {"type":"done"}\n\n')
   elif '/jobs/' in url: deleted.append(route.request.method);gate.set();await route.fulfill(json={'status':'cancelled'})
   else: await route.fulfill(status=204)
  await context.route('https://ui-qa.invalid/**',mock)
  page=await context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
  checks=[]
  for route in ['index.html','architecture.html','topics/coding.html','chat.html']:
   await page.goto(origin+'/'+route)
   await page.locator('.nav-toggle').click()
   await page.locator('.menu-topics a').last.wait_for()
   assert await page.locator('.menu-primary').get_by_role('link',name='Status',exact=True).get_attribute('href') == origin+'/status/'
   assert await page.locator('.menu-topics a').count()==25
   assert await page.locator('#menu-search').evaluate('(e)=>e===document.activeElement')
   await page.locator('#menu-search').fill('coding')
   assert await page.locator('.menu-topics a:visible').count()==1
   await page.locator('#menu-search').fill('zzzzzz')
   assert await page.locator('.menu-empty').is_visible()
   await page.keyboard.press('Escape')
   assert await page.locator('.site-menu').is_hidden()
   assert await page.locator('.nav-toggle').evaluate('(e)=>e===document.activeElement')
   checks.append(route+': 25 menu topics, filter, empty result, Escape and focus return')
  assert '3B' not in await page.locator('.model-picker').inner_text()
  await page.wait_for_function("document.querySelector('#connection-status').hidden")
  await page.locator('#prompt').fill('Fixture only')
  await page.locator('#send-button').click()
  await page.get_by_role('button',name='Stop response').wait_for()
  center=await page.locator('#send-button').evaluate('''e=>{const a=e.getBoundingClientRect(),b=e.querySelector('rect').getBoundingClientRect();return [Math.abs(a.x+a.width/2-b.x-b.width/2),Math.abs(a.y+a.height/2-b.y-b.height/2)]}''')
  assert max(center)<.1,center
  orbit=page.locator('.assistant-orbit').last
  assert await orbit.locator('.orbit-core').evaluate("e=>getComputedStyle(e).animationName")=='orbit-heartbeat'
  await orbit.click(click_count=5,delay=90)
  assert await orbit.evaluate("e=>e.classList.contains('orbit-eclipse')")
  await page.emulate_media(reduced_motion='reduce')
  assert await orbit.locator('.orbit-core').evaluate("e=>getComputedStyle(e).animationName")=='none'
  await page.get_by_role('button',name='Stop response').click()
  await page.get_by_role('button',name='Send message',exact=True).wait_for()
  assert deleted==['DELETE'],deleted
  checks+=['quiet header and healthy connection hidden','SVG Stop centered within 0.1px','busy assistant pulse and five-tap Easter egg','reduced motion disables heartbeat','explicit Stop sends one cancellation']
  for width in [390,700,1440]:
   await page.set_viewport_size({'width':width,'height':844})
   for route in ['chat.html','index.html','topics/coding.html']:
    await page.goto(origin+'/'+route)
    assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth'),(width,route)
    await page.locator('.nav-toggle').click()
    await page.locator('.menu-topics a').last.wait_for()
    assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    await page.keyboard.press('Escape')
   checks.append(f'{width}px: chat, footer and topic menu fit viewport')
  await page.set_viewport_size({'width':1440,'height':900})
  await page.goto(origin+'/index.html')
  await page.locator('.footer').scroll_into_view_if_needed()
  await page.screenshot(path=str(ROOT/'docs/screenshots/footer-desktop.png'))
  await page.locator('.nav-toggle').click()
  await page.screenshot(path=str(ROOT/'docs/screenshots/topic-menu.png'))
  await page.keyboard.press('Escape')
  await page.locator('.footer').get_by_role('button',name='Topics').click()
  await page.locator('.menu-topics a').last.wait_for()
  await page.keyboard.press('Escape')
  checks.append('footer Topics button opens the shared menu')
  await check_status(page, origin)
  checks+=['status: live fixture state stays separate from recorded history; fits 390px','status: refresh handles degraded, unavailable and unexpected health payloads','status: observed timer survives reload and discards stale observations','status: bundled history fallback and JSON download']
  await check_chat_discovery(browser, origin)
  checks.append('chat: config loads once, refreshes only when shared health fails, and preserves custom endpoints')
  await check_socket_chat(browser, origin)
  checks.append('chat: WebSocket-first delivery, live sanitized Markdown and syntax highlighting, citations, and JSON fallback')
  await check_research_controls(browser, origin)
  checks.append('chat: Quick Tunnel event windows, early pause, live thinking, selected read, steering, and conversation cap')
  await check_model_switcher(browser, origin)
  checks.append('chat: composer model menu, keyboard and dismissal, Deep admin lock, and mobile layout')
  assert not errors,errors
  (ROOT/'docs/INTERACTION_QA.json').write_text(json.dumps({'fixture':'mock API, not live inference','checks':checks,'stop_center_error_px':center,'page_errors':errors},indent=2)+'\n')
  print(json.dumps({'checks':len(checks),'stop_center_error_px':center,'errors':errors}))
  await browser.close()
if __name__ == '__main__':
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT))) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(main(f'http://127.0.0.1:{server.server_port}'))
        finally:
            server.shutdown()
