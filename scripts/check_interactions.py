"""Frontend navigation/motion QA. Mock API only; no live inference."""
import asyncio, base64, json
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
import os
from pathlib import Path
import re
from threading import Thread
from playwright.async_api import async_playwright, expect
ROOT=Path(__file__).resolve().parents[1]
OUT=Path(os.getenv('OPENLENS_QA_OUT', ROOT/'docs'))


class QuietHandler(SimpleHTTPRequestHandler):
    def translate_path(self, path):
        return super().translate_path(path.removeprefix('/openlens') if path.startswith('/openlens/') else path)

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
    captures = OUT if os.getenv('OPENLENS_QA_OUT') else ROOT/'docs/screenshots'
    await page.screenshot(path=str(captures/'status-desktop.png'), animations='disabled')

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
        await page.goto(origin + '/chat/')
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
        await page.evaluate("document.documentElement.dataset.theme='dark'")
        await page.locator('#header-settings').click()
        close = page.get_by_role('button', name='Close settings')
        await expect(close.locator('svg')).to_be_visible()
        assert await close.evaluate("el => getComputedStyle(el).color === 'rgb(240, 240, 240)' && getComputedStyle(el.querySelector('path')).stroke === getComputedStyle(el).color")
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
        elif path.startswith('/api/trending'):
            payload = {'geo': 'US', 'items': []}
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
        await page.goto(origin + '/chat/')
        await page.wait_for_function("document.querySelector('#connection-status').hidden")
        await page.locator('#prompt').fill('Which item is on the page?')
        await page.get_by_role('button', name='Send message').click()
        ws = await asyncio.wait_for(connections.get(), timeout=5)
        for phase, label in [('provider_wait', 'Waiting for hosted capacity'), ('provider_resume', 'Hosted request resumed')]:
            ws.send(json.dumps({'type': 'status', 'phase': phase, 'message': label}))
            await expect(page.locator('.message.assistant:last-child summary').filter(has_text=label)).to_be_visible()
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
        await expect(page.get_by_role('button', name='Stop generating')).to_be_visible()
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
    cancellations = []
    captured = []
    events = asyncio.Queue()
    target = {'key': 'T2', 'kind': 'page', 'label': 'Resource budget', 'location': 'https://example.org/resources'}
    context = await browser.new_context(viewport={'width': 390, 'height': 844})
    await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa')")
    page = await context.new_page()

    async def api(route):
        path = route.request.url.removeprefix(endpoint)
        cors = {'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Methods': 'GET, POST, DELETE, OPTIONS',
                'Access-Control-Allow-Headers': 'content-type'}
        if route.request.method == 'OPTIONS':
            return await route.fulfill(status=204, headers=cors)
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
        elif path == '/jobs/research-qa' and route.request.method == 'DELETE':
            cancellations.append(path)
            events.put_nowait({'type': 'done'})
            payload = {'status': 'cancelled'}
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
                events.put_nowait({'type': 'status', 'phase': 'agent', 'issue': 'planner',
                                   'message': 'The model did not return a usable action.'})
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
        await page.goto(origin + '/chat/')
        await page.wait_for_function("url => JSON.parse(localStorage.getItem('openlens.settings'))?.endpoint === url", arg=endpoint)
        await expect(page.locator('#connection-status')).to_be_hidden()
        await page.locator('#deep-toggle').check()
        await page.locator('#research-toggle').check()
        await page.locator('#prompt').fill('Check the system resource budget')
        await page.locator('#send-button').click()
        await expect(page.get_by_role('heading', name='Agent Activity')).to_be_visible()
        await expect(page.locator('#research-think-text')).to_have_text('Check the published resource figures.')
        await expect(page.locator('.research-notes summary')).to_have_text(re.compile(r'^Thinking.*\d+\.\ds$'))
        assert await page.locator('.research-notes').evaluate('details => details.open')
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
        await expect(page.locator('#research-feedback')).to_have_text('Research ended with a limitation: the planner could not complete a step.')
        await expect(page.locator('.conversation-limit')).to_contain_text('2-message limit')
        await expect(page.locator('#send-button')).to_be_disabled()
        assert [command['action'] for command in commands] == ['pause', 'steer', 'read', 'resume', 'finish'], commands
        assert commands[1]['instruction'] == 'Prioritize the RAM limit.' and captured[0]['conversation_messages'] == 1
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        await page.locator('#research-close').click()
        await page.get_by_role('button', name='Start a new conversation').click()
        await expect(page.locator('.conversation-limit')).to_be_hidden()
        await page.locator('#prompt').fill('Verify mobile cancellation')
        await page.get_by_role('button', name='Send message').click()
        await page.locator('#research-pause').click()
        await expect(page.locator('#research-instruction')).to_be_enabled()
        await page.get_by_role('button', name='Stop research').click()
        await expect(page.locator('#research-feedback')).to_have_text('Research stopped.')
        assert cancellations == ['/jobs/research-qa']
    finally:
        await context.close()


async def check_model_switcher(browser, origin):
    context = await browser.new_context(viewport={'width': 390, 'height': 844})
    await context.add_init_script("localStorage.setItem('openlens.consent.v1','accepted')")
    page = await context.new_page()
    endpoint = 'https://model-fixture.invalid'
    headers = {'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
               'Access-Control-Allow-Headers': 'content-type'}
    requests = []

    async def mock(route):
        if route.request.method == 'OPTIONS':
            return await route.fulfill(status=204, headers=headers)
        if route.request.url.endswith('/health'):
            payload = {'status': 'ok', 'model_id': 'fast', 'model_ready': True, 'active_jobs': 1,
                       'default_model': 'qwen4-35b-a3b', 'gpu': {'state':'BOOTING','phase_label':'Booting & loading model (~4–5 min for Qwen4 / ~2–3 min for Qwen3)',
                       'presets': {'qwen4-35b-a3b': {'state':'waking'}, 'qwen3-30b-a3b': {'state':'pending'}}},
                       'models': [{'id':'fast','ready':True},{'id':'qwen4-35b-a3b','ready':False},{'id':'qwen3-30b-a3b','ready':False}]}
            return await route.fulfill(json=payload, headers=headers)
        if route.request.url.endswith('/enqueue'):
            requests.append(route.request.post_data_json)
            return await route.fulfill(json={'job_id': 'route-test', 'position': 0}, headers=headers)
        if route.request.url.endswith('/stream/route-test'):
            frames = [{'type': 'thinking', 'phase': 'answer', 'content': 'Check 6 × 7.'},
                      {'type': 'token', 'content': f'Answer from the {requests[-1]["model"]} fixture.'},
                      {'type': 'metrics', 'tok_per_sec': 21.8, 'ttft_ms': 1600, 'completion_tokens': 310, 'backend_kind': 'fast_cpu', 'final': True}, {'type': 'done'}]
            return await route.fulfill(content_type='text/event-stream', headers=headers,
                body=''.join(f'data: {json.dumps(frame)}\n\n' for frame in frames))
        await route.fulfill(status=404, headers=headers)

    try:
        await page.route(origin + '/config.json', lambda route: route.fulfill(json={'endpoint': endpoint}))
        await page.route(endpoint + '/**', mock)
        await page.goto(origin + '/chat/')
        await expect(page.locator('#gpu-banner')).to_contain_text('Booting & loading model')
        await expect(page.locator('#gpu-toggle')).to_have_text('Stop GPU')
        model = page.locator('#composer #model-preset')
        menu = page.get_by_role('menu', name='Available models')
        everyday = menu.locator('[data-model=fast]')
        gpu = menu.locator('[data-model=qwen4-35b-a3b]')
        await expect(model).to_have_text('Fast CPU')
        await model.press('ArrowDown')
        await expect(gpu).to_be_focused()
        await expect(gpu).to_have_attribute('aria-checked', 'true')
        await expect(gpu).to_contain_text('Waking')
        await expect(gpu).to_contain_text('16K')
        await page.keyboard.press('ArrowDown')
        await expect(menu.locator('[data-model=qwen3-30b-a3b]')).to_be_focused()
        await expect(menu.locator('[data-model=qwen3-30b-a3b]')).to_contain_text('Pending')
        await page.keyboard.press('ArrowDown')
        await expect(everyday).to_be_focused()
        popup, composer = await menu.bounding_box(), await page.locator('#composer').bounding_box()
        assert popup['y'] + popup['height'] <= composer['y']
        await page.keyboard.press('Escape')
        await expect(menu).to_be_hidden()
        await expect(model).to_be_focused()
        await model.click()
        await page.locator('#prompt').click()
        await expect(menu).to_be_hidden()
        await model.click()
        await everyday.click()
        await expect(model).to_have_text('Fast CPU')
        await expect(page.locator('#gpu-banner')).to_be_hidden()
        await expect(page.locator('#send-button')).to_be_enabled()
        await page.locator('#prompt').fill('Compute the example.')
        await page.locator('#send-button').click()
        await expect(page.get_by_text('Answer from the fast fixture.')).to_be_visible()
        await expect(page.locator('.telemetry-pill')).to_contain_text('21.8 tok/s · 1.6s TTFT · 310 tok · Fast CPU')
        await expect(page.locator('.telemetry-pill')).to_have_attribute('data-final', 'true')
        await expect(page.locator('.thinking-pill summary')).to_contain_text('Thought for')
        assert not await page.locator('.thinking-pill').evaluate('details => details.open')
        await page.get_by_role('button', name='Edit & resend').click()
        await expect(page.locator('#prompt')).to_have_value('Compute the example.')
        await page.locator('#prompt').fill('Second draft.')
        await page.locator('#prompt').press('Enter')
        await expect(page.locator('#messages .user-bubble')).to_have_text('Second draft.')
        await page.get_by_role('button', name='Regenerate').click()
        await expect(page.get_by_role('button', name='Regenerate')).to_be_visible()
        assert [request['model'] for request in requests] == ['fast', 'fast', 'fast']
        assert [request['messages'][-1]['content'] for request in requests] == ['Compute the example.', 'Second draft.', 'Second draft.']
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    finally:
        await context.close()


async def check_live_and_launch(browser, origin):
    site = origin + '/openlens'
    endpoint = 'https://presence-fixture.invalid'
    context = await browser.new_context(viewport={'width': 390, 'height': 844})
    await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa'); Object.defineProperty(navigator,'webdriver',{get:()=>false});")
    page = await context.new_page()
    errors, frames, wakes = [], [], []
    page.on('pageerror', lambda error: errors.append(str(error)))
    state = {'state': 'SLEEPING', 'phase_label': 'Sleeping', 'wake_available': True, 'retry_after_sec': 0}
    active = {'chat': 0, 'docs': 0, 'home': 0, 'live': 0}
    channel = None

    def snapshot():
        return {'type': 'presence', 'active_humans': sum(active.values()), 'pages': active, 'gpu': state,
                'router': {'status': 'ok', 'fallback_ready': True, 'model_ready': True, 'fallback_model': 'Qwen3-1.7B'},
                'metrics': {'fast': {'avg_tok_s': 21.8, 'median_ttft_ms': 1600}}}

    def socket(connection):
        nonlocal channel
        channel = connection

        def receive(raw):
            heartbeat = json.loads(raw)
            frames.append(heartbeat)
            for key in active:
                active[key] = int(key == heartbeat['page'] and heartbeat['visible'] and heartbeat['interacted'] and not heartbeat['webdriver'])
            connection.send(json.dumps({'type': 'pong'}))
            connection.send(json.dumps(snapshot()))

        connection.on_message(receive)

    async def api(route):
        headers = {'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Headers': 'content-type'}
        path = route.request.url.removeprefix(endpoint)
        if route.request.method == 'OPTIONS':
            return await route.fulfill(status=204, headers=headers)
        if path == '/api/gpu/wake':
            wakes.append(route.request.post_data_json)
            state.update(state='QUEUED_ON_KAGGLE', phase_label='Queued on Kaggle (waiting for free T4)', boot_elapsed_sec=4, manual_stop_hold=False)
            channel.send(json.dumps(snapshot()))
            return await route.fulfill(json={**state, 'started': True}, headers=headers)
        if path == '/api/gpu/stop':
            state.update(state='SLEEPING', phase_label='Sleeping', manual_stop_hold=True)
            channel.send(json.dumps(snapshot()))
            return await route.fulfill(json=state, headers=headers)
        if path == '/health':
            return await route.fulfill(json={'status': 'ok', 'model_ready': True, 'gpu': state}, headers=headers)
        return await route.fulfill(json=snapshot(), headers=headers)

    try:
        await page.route(site + '/config.json', lambda route: route.fulfill(json={'endpoints': [endpoint]}))
        await page.route(endpoint + '/**', api)
        await page.route_web_socket('wss://presence-fixture.invalid/ws/presence', socket)
        await page.goto(site + '/live/')
        await expect(page.locator('.live-board')).to_have_attribute('data-connected', 'true')
        await expect(page.locator('#live-connection')).to_be_hidden()
        await expect(page.locator('#human-count')).to_have_text('0')
        await page.evaluate("window.dispatchEvent(new PointerEvent('pointermove'))")
        assert len(frames) == 1
        await page.mouse.move(30, 130)
        await expect(page.locator('#humans-live')).to_have_text('1')
        await expect(page.locator('#gpu-state')).to_have_text('Sleeping')
        await expect(page.locator('#model-speeds')).to_contain_text('21.8 tok/s · 1.6s TTFT')
        await page.get_by_role('button', name='Start GPU', exact=True).click()
        await expect(page.locator('#gpu-state')).to_have_text('Queued for Cloud GPU (waiting for free T4)')
        await expect(page.locator('#wake-gpu')).to_have_text('Stop GPU')
        await page.get_by_role('button', name='Stop GPU', exact=True).click()
        await expect(page.locator('#gpu-detail')).to_contain_text('GPU paused manually')
        await page.get_by_role('button', name='Start GPU', exact=True).click()
        assert wakes[0]['session_id'] == frames[-1]['session_id']
        state.update(state='LIVE', phase_label='Live on 2× T4', active_model='Qwen3-30B-A3B-abliterated', active_model_id='qwen3-30b-a3b', uptime_sec=3,
                     presets={'qwen3-30b-a3b': {'state': 'live', 'wake_available': False}, 'qwen4-35b-a3b': {'state': 'sleeping', 'wake_available': False}})
        channel.send(json.dumps(snapshot()))
        await expect(page.locator('#gpu-state')).to_have_text('Live on 2× T4')
        await page.screenshot(path=str(OUT/'live-mobile.png'))
        await page.goto(site + '/chat/')
        launch = page.locator('#launch-intro')
        await expect(page.get_by_role('heading', name='Qwen4 35B')).to_be_visible()
        await launch.press('ArrowRight')
        await expect(page.get_by_role('heading', name='Qwen3 30B')).to_be_visible()
        emblem = launch.locator('.launch-emblem')
        logo = emblem.locator('#launch-qwen')
        await expect(logo).to_have_js_property('naturalWidth', 256)
        await expect(emblem).to_have_css('animation-name', 'lens-birth')
        await expect(logo).to_have_css('animation-name', 'qwen-float')
        assert await launch.evaluate("panel => getComputedStyle(panel).backgroundColor === 'rgba(0, 0, 0, 0)' && getComputedStyle(panel).borderTopWidth === '0px'")
        center_error = await page.locator('#launch-dismiss').evaluate('''button => {
            const target = button.getBoundingClientRect(), cross = button.querySelector('path').getBoundingClientRect();
            return Math.hypot(target.x + target.width/2 - cross.x - cross.width/2, target.y + target.height/2 - cross.y - cross.height/2);
        }''')
        assert center_error <= .5, center_error
        await page.locator('#prompt').click(trial=True)
        await page.emulate_media(reduced_motion='reduce')
        await expect(emblem).to_have_css('animation-name', 'none')
        await expect(logo).to_have_css('animation-name', 'none')
        await page.get_by_role('button', name='Try 30B').click()
        await expect(page.locator('#prompt')).to_have_value('Compare local and cloud AI inference. Explain the privacy, cost, and performance trade-offs.')
        await expect(page.locator('#model-label')).to_have_text('30B GPU')
        await expect(launch).to_be_hidden()
        await page.locator('#sidebar-toggle').click()
        await page.locator('#launch-replay').click()
        await page.screenshot(path=str(OUT/'launch-mobile.png'))
        await page.get_by_role('button', name="Dismiss what's new").click()
        await expect(page.locator('#launch-intro')).to_be_hidden()
        await page.reload()
        await expect(page.locator('#launch-intro')).to_be_hidden()
        await page.locator('#sidebar-toggle').click()
        await page.locator('#launch-replay').click()
        await expect(page.locator('#launch-intro')).to_be_visible()
        await expect(page.locator('#sidebar-toggle')).to_have_attribute('aria-expanded', 'false')
        await page.set_viewport_size({'width': 1366, 'height': 768})
        await page.evaluate("document.documentElement.dataset.theme='dark'")
        await page.screenshot(path=str(OUT/'launch-desktop-dark.png'))
        await page.goto(site + '/architecture.html?from=bookmark#resources')
        await page.wait_for_url('**/architecture/?from=bookmark#resources')
        await expect(page.locator('.guide-card')).to_have_count(25)
        await page.goto(site + '/topics/coding/')
        await expect(page.get_by_role('navigation', name='On this page')).to_be_visible()
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        assert not errors, errors
    finally:
        await context.close()


async def check_nvidia_reviews(browser, origin):
    endpoint = 'https://nvidia-fixture.invalid'
    headers = {'Access-Control-Allow-Origin': origin, 'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
               'Access-Control-Allow-Headers': 'content-type'}
    catalog = json.loads((ROOT/'backend'/'nvidia_models.json').read_text(encoding='utf-8'))['models']
    models = [{**row, 'id': 'nvidia:' + row['id'], 'ready': row['status'] in {'working', 'intermittent'}} for row in catalog]
    models.append({'id': 'nvidia:fixture/discontinued', 'name': 'Fixture model', 'status': 'deprecated', 'ready': False})
    flux = 'nvidia:black-forest-labs/flux.2-klein-4b'
    next(row for row in models if row['id']==flux).update(ready=True,status='working')
    artifact = 'fixtureartifacts' * 2
    image = base64.b64decode('iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a8MEAAAAASUVORK5CYII=')
    requests = []
    context = await browser.new_context(viewport={'width': 1366, 'height': 768}, has_touch=True)
    await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa')")
    page = await context.new_page()
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    async def mock(route):
        if route.request.method == 'OPTIONS':
            return await route.fulfill(status=204, headers=headers)
        if route.request.url.endswith('/health'):
            return await route.fulfill(json={'status': 'ok', 'model_ready': True, 'gpu': {'state': 'sleeping', 'wake_available': False},
                'models': [{'id': 'fast', 'ready': True}, *models], 'routing': {'auto': True}}, headers=headers)
        if route.request.url.endswith('/enqueue'):
            requests.append(route.request.post_data_json)
            return await route.fulfill(json={'job_id': 'nvidia-test', 'position': 0}, headers=headers)
        if route.request.url.endswith('/stream/nvidia-test'):
            is_image = requests[-1]['messages'][-1]['content'].startswith('/image ')
            frames = [{'type':'status','phase':'model_route','model':'FLUX.2 Klein 4B' if is_image else 'Laguna XS 2.1','auto_routed':not is_image},
                      {'type':'image','artifact_id':artifact} if is_image else {'type':'token','content':'Hosted answer fixture.'}, {'type':'done'}]
            return await route.fulfill(content_type='text/event-stream', headers=headers, body=''.join('data: '+json.dumps(frame)+'\n\n' for frame in frames))
        if route.request.url.endswith('/artifacts/'+artifact):
            return await route.fulfill(content_type='image/png', headers=headers, body=image)
        await route.fulfill(status=404, headers=headers)

    try:
        await page.route(origin + '/config.json', lambda route: route.fulfill(json={'endpoint': endpoint}))
        await page.route(endpoint + '/**', mock)
        await page.goto(origin + '/chat/')
        launch = page.locator('#launch-intro')
        await expect(launch).to_have_attribute('data-slide', 'qwen4-35b-a3b')
        await expect(page.locator('#launch-badge')).to_have_text('Pending')
        await expect(page.locator('#launch-play, #launch-jump')).to_have_count(0)
        await expect(launch).to_have_attribute('data-slide', 'qwen3-30b-a3b', timeout=11000)
        await launch.press('ArrowRight')
        await expect(launch).to_have_attribute('data-slide', models[0]['id'])
        logo = page.locator('#launch-hosted-logo')
        await expect(logo).to_have_attribute('src', re.compile(r'/minimaxai\.png$'))
        await expect(logo).to_be_visible()
        box = await launch.bounding_box()
        x, y = box['x']+box['width']*.67, box['y']+box['height']*.55
        await page.mouse.move(x,y)
        await page.mouse.down()
        await page.mouse.move(x-155,y,steps=8)
        await page.mouse.up()
        await expect(launch).to_have_attribute('data-slide', models[1]['id'])
        await expect(page.locator('#launch-title')).to_have_text(models[1]['name'])
        await expect(logo).to_have_attribute('src', re.compile(r'/mistralai\.png$'))
        await expect(logo).to_be_visible()
        await launch.press('ArrowRight')
        await expect(logo).to_have_attribute('src', re.compile(r'/moonshotai\.png$'))
        await expect(logo).to_be_visible()
        await launch.press('ArrowRight')
        await expect(launch).to_have_attribute('data-slide', models[3]['id'])
        logo = page.locator('#launch-hosted-logo')
        await expect(logo).to_have_attribute('src', re.compile(r'/nvidia\.png$'))
        await page.wait_for_function("document.getElementById('launch-hosted-logo').naturalWidth > 0")
        await page.wait_for_timeout(330)
        for repeat in range(4):
            await page.locator('#launch-logo-button').click()
        await expect(launch).to_have_attribute('data-egg', 'rise')
        await page.locator('.launch-logo-motion').evaluate("node=>{const animation=node.getAnimations()[0]; animation.pause(); animation.currentTime=315;}")
        await page.screenshot(path=str(OUT/'nemotron-egg-desktop.png'))
        await expect(launch).not_to_have_attribute('data-egg', 'rise',timeout=3000)
        for repeat in range(4):
            await page.locator('#launch-logo-button').click()
        await expect(launch).not_to_have_attribute('data-egg', 'rise')
        await page.screenshot(path=str(OUT/'nvidia-showcase-desktop.png'))
        assert not requests
        await expect(page.locator('#model-label')).to_have_text('Fast CPU')
        await page.set_viewport_size({'width': 390, 'height': 844})
        await page.emulate_media(reduced_motion='reduce')
        cdp = await context.new_cdp_session(page)
        box = await launch.bounding_box()
        x, y = box['x']+box['width']*.74, box['y']+box['height']*.52
        assert await page.evaluate('([x,y])=>document.elementFromPoint(x,y)?.closest("#launch-intro") !== null', [x,y])
        await cdp.send('Input.dispatchTouchEvent', {'type':'touchStart','touchPoints':[{'x':x,'y':y,'id':1}]})
        for shift in (34,72,115):
            await cdp.send('Input.dispatchTouchEvent', {'type':'touchMove','touchPoints':[{'x':x-shift,'y':y,'id':1}]})
        await cdp.send('Input.dispatchTouchEvent', {'type':'touchEnd','touchPoints':[]})
        await expect(launch).to_have_attribute('data-slide', models[4]['id'])
        await page.locator('#launch-dismiss').click()
        await page.locator('#model-preset').click()
        menu = page.get_by_role('menu', name='Available models')
        await expect(menu.locator('[data-model]')).to_have_count(len(models)+3)
        await expect(page.get_by_role('link', name=re.compile('Model usage & privacy'))).to_have_attribute('href','../third-party-models/')
        for query, badge in [('Gemma 3 4B', 'Unavailable'), ('FLUX 3 Image Klein','Unavailable'),
                             ('Nemotron 3.5 Embed 1B', 'Working · API only'), ('Fixture model', 'Deprecated')]:
            await page.locator('#model-search').fill(query)
            row = menu.locator('[data-model]:visible')
            await expect(row).to_have_count(1)
            await expect(row.first.locator('.model-badge')).to_have_text(badge)
            await expect(row.first).to_be_disabled()
        await page.locator('#model-search').fill('GLM 5.3')
        await expect(menu.locator('[data-model]:visible .model-badge')).to_have_text('Intermittent')
        await expect(menu.locator('[data-model]:visible')).to_be_enabled()
        await page.locator('#model-search').fill('Bolt')
        await expect(menu.locator('[data-model]:visible .model-badge')).to_have_text('Working')
        await page.screenshot(path=str(OUT/'nvidia-picker-mobile.png'))
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        await page.locator('#model-search').press('Enter')
        await expect(page.locator('#model-label')).to_have_text('Nemotron 3.5 Bolt')
        assert not requests
        auto = page.get_by_role('checkbox', name='Auto', exact=True)
        await expect(auto).not_to_be_checked()
        await auto.check()
        await page.locator('#prompt').fill('Say hello.')
        await page.locator('#send-button').click()
        await expect(page.get_by_text('Hosted answer fixture.')).to_be_visible()
        await expect(page.locator('.assistant-route').last).to_have_text('Laguna XS 2.1 · Auto')
        assert len(requests)==1 and requests[0]['model']=='nvidia:nvidia/nemotron-3.5-bolt-e4b' and requests[0]['auto_route'], requests
        await page.locator('#prompt').fill('/image a glass prism')
        await page.locator('#send-button').click()
        await expect(page.get_by_role('img', name='Generated image')).to_be_visible()
        await expect(page.get_by_role('link', name='Download image')).to_have_attribute('href', re.compile(r'^blob:'))
        assert not await page.evaluate("localStorage.getItem('openlens.chats').includes('blob:')")
        await page.screenshot(path=str(OUT/'generated-image-mobile-fixture.png'))
        await page.locator('#sidebar-toggle').click()
        await page.locator('#launch-replay').click()
        await expect(launch).to_be_visible()
        await page.locator('#launch-dismiss').click()
        await expect(page.get_by_text('Hosted answer fixture.')).to_be_visible()
        await page.goto(origin + '/third-party-models/')
        await expect(page.get_by_role('heading', name='Third-party models', exact=True)).to_be_visible()
        await expect(page.get_by_role('heading', name='Retention and deletion')).to_be_visible()
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        await page.screenshot(path=str(OUT/'model-privacy-mobile.png'),full_page=True)
        assert not errors, errors
    finally:
        await context.close()


async def check_sidebar_and_actions(browser, origin):
    context = await browser.new_context(viewport={'width': 1366, 'height': 768}, reduced_motion='reduce')
    await context.add_init_script("localStorage.setItem('openlens.consent.v1','qa');localStorage.setItem('openlens_seen_30b_intro','1');")
    page = await context.new_page()
    try:
        await page.goto(origin + '/chat/?qa=1')
        await page.evaluate("OpenLensQA.seed([{role:'user',content:'hi'},{role:'assistant',content:'Hello! How can I help?'}])")
        sidebar = page.locator('#chat-sidebar')
        toggle = page.locator('#sidebar-toggle')
        await expect(toggle).to_have_attribute('aria-expanded', 'true')
        assert not await sidebar.evaluate('panel => panel.innerText.includes("Saved in this browser")')
        user = page.locator('.message.user')
        bubble, actions = await user.locator('.user-bubble').bounding_box(), await user.locator('.message-actions').bounding_box()
        assert actions['y'] >= bubble['y'] + bubble['height'] and abs(actions['x'] + actions['width'] - bubble['x'] - bubble['width']) <= 1
        await expect(user.get_by_role('button', name='Copy Markdown')).to_be_visible()
        await expect(user.get_by_role('button', name='Edit & resend')).to_be_visible()
        await page.evaluate("document.documentElement.dataset.theme='dark'")
        await page.screenshot(path=str(OUT/'chat-desktop-dark.png'))
        await toggle.click()
        await expect(sidebar).to_be_hidden()
        await page.reload()
        await expect(toggle).to_have_attribute('aria-expanded', 'false')
        assert (await page.locator('.chat-main').bounding_box())['width'] >= 1365
        await toggle.click()
        await expect(sidebar).to_be_visible()
        await page.set_viewport_size({'width': 390, 'height': 844})
        await expect(toggle).to_have_attribute('aria-expanded', 'false')
        assert await sidebar.evaluate('panel => panel.inert')
        await toggle.click()
        await expect(sidebar.get_by_role('button', name='Close sidebar', exact=True)).to_be_focused()
        await page.keyboard.press('Escape')
        await expect(toggle).to_have_attribute('aria-expanded', 'false')
        await expect(toggle).to_be_focused()
        assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
    finally:
        await context.close()


async def main(origin):
 OUT.mkdir(parents=True, exist_ok=True)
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
  await context.route(origin + '/config.json', lambda route: route.fulfill(json={'endpoint': 'https://ui-qa.invalid'}))
  page=await context.new_page();page.on('pageerror',lambda e:errors.append(str(e)))
  checks=[]
  for route in ['','architecture/','topics/coding/','chat.html']:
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
  await page.get_by_role('button',name='Stop generating').wait_for()
  center=await page.locator('#send-button').evaluate('''e=>{const a=e.getBoundingClientRect(),b=e.querySelector('rect').getBoundingClientRect();return [Math.abs(a.x+a.width/2-b.x-b.width/2),Math.abs(a.y+a.height/2-b.y-b.height/2)]}''')
  assert max(center)<.1,center
  orbit=page.locator('.assistant-orbit').last
  assert await orbit.locator('.orbit-core').evaluate("e=>getComputedStyle(e).animationName")=='orbit-heartbeat'
  await orbit.click(click_count=5,delay=90)
  assert await orbit.evaluate("e=>e.classList.contains('orbit-eclipse')")
  await page.emulate_media(reduced_motion='reduce')
  assert await orbit.locator('.orbit-core').evaluate("e=>getComputedStyle(e).animationName")=='none'
  await page.get_by_role('button',name='Stop generating').click()
  await page.get_by_role('button',name='Send message',exact=True).wait_for()
  assert deleted==['DELETE'],deleted
  checks+=['quiet header and healthy connection hidden','SVG Stop centered within 0.1px','busy assistant pulse and five-tap Easter egg','reduced motion disables heartbeat','explicit Stop sends one cancellation']
  for width in [390,700,1440]:
   await page.set_viewport_size({'width':width,'height':844})
   for route in ['chat.html','','topics/coding/']:
    await page.goto(origin+'/'+route)
    viewport = await page.evaluate('''() => ({width: innerWidth, scroll: document.documentElement.scrollWidth,
      overflow: [...document.querySelectorAll('body *')].map(element => {
        const bounds = element.getBoundingClientRect();
        return {tag: element.tagName, className: String(element.className), id: element.id,
          left: bounds.left, right: bounds.right, width: bounds.width};
      }).filter(bounds => bounds.right > innerWidth || bounds.left < 0).slice(0, 20)})''')
    if viewport['scroll'] > viewport['width']:
     await page.screenshot(path=str(OUT/f'overflow-{width}-{route.replace("/", "-") or "home"}.png'))
    assert viewport['scroll'] <= viewport['width'], (width, route, viewport)
    await page.locator('.nav-toggle').click()
    await page.locator('.menu-topics a').last.wait_for()
    assert await page.evaluate('document.documentElement.scrollWidth<=innerWidth')
    await page.keyboard.press('Escape')
   checks.append(f'{width}px: chat, footer and topic menu fit viewport')
  await page.set_viewport_size({'width':1440,'height':900})
  await page.goto(origin+'/')
  await page.locator('.footer').scroll_into_view_if_needed()
  await page.screenshot(path=str(OUT/'footer-desktop.png'))
  await page.locator('.nav-toggle').click()
  await page.screenshot(path=str(OUT/'topic-menu.png'))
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
  checks.append('chat: mobile Research Stop cancels with the activity pane open')
  await check_model_switcher(browser, origin)
  checks.append('chat: per-turn model selector, waking fallback, keyboard navigation, thinking collapse, edit and regenerate')
  await check_live_and_launch(browser, origin)
  checks += ['live: trusted presence, WebSocket round trip, manual wake and live transition', 'chat: borderless launch, centered dismissal, reduced motion and replay', 'Pages mount: legacy query/hash redirect and clean Hub/topic assets']
  await check_nvidia_reviews(browser, origin)
  checks += ['Hosted models: catalog health, keyboard selection, privacy link and opt-in Auto route reporting', 'What’s New: auto-rotation, desktop drag, mobile swipe and one-time logo effect', 'Image fixture: transient rendered image and download without browser history bytes']
  await check_sidebar_and_actions(browser, origin)
  checks += ['chat: persisted desktop sidebar, mobile drawer and focus restore', 'chat: icon actions align below the user bubble']
  assert not errors,errors
  (OUT/'INTERACTION_QA.json').write_text(json.dumps({'fixture':'mock API, not live inference','checks':checks,'stop_center_error_px':center,'page_errors':errors},indent=2)+'\n')
  print(json.dumps({'checks':len(checks),'stop_center_error_px':center,'errors':errors}))
  await browser.close()
if __name__ == '__main__':
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT))) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(main(f'http://127.0.0.1:{server.server_port}'))
        finally:
            server.shutdown()
