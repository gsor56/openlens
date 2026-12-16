"""Homepage media and motion acceptance with no inference or GPU wake calls."""
import asyncio
import json
import os
from functools import partial
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from threading import Thread

from playwright.async_api import async_playwright, expect

ROOT = Path(__file__).resolve().parents[1]
OUT = Path(os.getenv('OPENLENS_QA_OUT', ROOT / 'local-ops' / 'landing-qa'))


class QuietHandler(SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


async def check_handoff(browser, origin, consent):
    context = await browser.new_context(viewport={'width': 1440, 'height': 900})
    if consent:
        await context.add_init_script("localStorage.setItem('openlens.consent.v1','fixture')")
    await context.add_init_script("localStorage.setItem('openlens.theme','dark')")
    page = await context.new_page()
    endpoint = 'https://water-qa.trycloudflare.com'
    received = []
    errors = []
    page.on('pageerror', lambda error: errors.append(str(error)))

    async def api(route):
        cors = {
            'Access-Control-Allow-Origin': origin,
            'Access-Control-Allow-Methods': 'GET, POST, OPTIONS',
            'Access-Control-Allow-Headers': 'content-type',
        }
        if route.request.method == 'OPTIONS':
            await route.fulfill(status=204, headers=cors)
            return
        path = route.request.url.removeprefix(endpoint)
        if path == '/health':
            payload = {'status': 'ok', 'model_ready': True}
        elif path.startswith('/api/trending'):
            payload = {'items': []}
        elif path == '/enqueue':
            received.append(route.request.post_data_json)
            payload = {'job_id': 'water-qa', 'websocket': True}
        else:
            raise AssertionError(path)
        await route.fulfill(json=payload, headers=cors)

    async def chat_socket(socket):
        def message(raw):
            event = json.loads(raw)
            if event['type'] == 'auth':
                socket.send(json.dumps({'type': 'ready'}))
            elif event['type'] == 'start':
                for frame in [
                    {'type': 'token', 'content': 'Fixture streamed answer.'},
                    {'type': 'metrics', 'tok_per_sec': 21.8, 'ttft_ms': 1600, 'completion_tokens': 6, 'total_ms': 1900, 'backend_kind': 'fast_cpu', 'model_id': 'fast', 'final': True},
                    {'type': 'done'},
                ]:
                    socket.send(json.dumps(frame))
        socket.on_message(message)

    async def presence_socket(socket):
        socket.on_message(lambda raw: socket.send(json.dumps({'type': 'pong'})))

    try:
        await page.route('**/config.json', lambda route: route.fulfill(json={'endpoint': endpoint}))
        await page.route(endpoint + '/**', api)
        await page.route_web_socket('wss://water-qa.trycloudflare.com/ws/water-qa', chat_socket)
        await page.route_web_socket('wss://water-qa.trycloudflare.com/ws/presence', presence_socket)
        await page.goto(origin)
        await page.locator('#home-search').check()
        await page.locator('#home-read').check()
        await page.locator('#home-model').select_option('fast')
        await page.locator('#home-prompt').fill('Explain wave interference.')
        await page.locator('#home-prompt').press('Enter')
        await page.wait_for_url('**/chat/')
        await expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
        await page.wait_for_function("sessionStorage.getItem('openlens_handoff') === null")
        if not consent:
            await expect(page.locator('#terms-modal')).to_be_visible()
            await page.wait_for_function("document.querySelector('#model-trigger').textContent.includes('Fast')")
            assert not received
            await page.locator('#accept-terms').check()
            await page.locator('#continue-chat').click()
        await expect(page.locator('.assistant .message-content').last).to_have_text('Fixture streamed answer.')
        await expect(page.locator('.telemetry-pill').last).to_contain_text('21.8')
        await page.wait_for_function("document.querySelector('[data-atmosphere-video]').paused")
        assert len(received) == 1, received
        assert received[0]['model'] == 'fast'
        assert received[0]['use_browser'] is True
        assert received[0]['deep_read'] is True
        assert not errors, errors
        await page.screenshot(path=str(OUT / f'handoff-consent-{consent}.png'))
    finally:
        await context.close()


async def check_landing(origin):
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(channel=os.getenv('OPENLENS_BROWSER_CHANNEL'), args=['--enable-unsafe-swiftshader'])
        page = await browser.new_page(viewport={'width': 1440, 'height': 900})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        await page.route('**/config.json', lambda route: route.fulfill(json={'endpoints': []}))
        await page.goto(origin)
        await expect(page.locator('#ol-preloader')).to_have_count(0, timeout=1200)
        await page.wait_for_function("document.querySelector('[data-atmosphere-video]').currentTime > 0")
        assert await page.locator('canvas').count() == 0
        await expect(page.locator('[data-preview-video]')).to_have_count(4)
        await expect(page.locator('#hero-status')).to_have_count(0)
        await expect(page.locator('[role="tab"]')).to_have_count(0)
        await page.wait_for_function('''() => [...document.querySelectorAll('[data-preview-video]')]
            .every(video => video.readyState >= 3 && !video.paused && video.currentTime > 0)''')
        await page.locator('.nav-toggle').click()
        menu = page.locator('.site-menu')
        await page.locator('.menu-topics a').last.wait_for()
        bounds = await menu.bounding_box()
        await page.mouse.move(bounds['x'] + 100, bounds['y'] + 500)
        await page.mouse.wheel(0, 640)
        await page.wait_for_function("document.querySelector('.site-menu').scrollTop > 0")
        await page.keyboard.press('Escape')
        before = await page.locator('[data-preview-video]').evaluate_all('(videos) => videos.map(video => video.getVideoPlaybackQuality().totalVideoFrames)')
        await page.wait_for_timeout(1000)
        after = await page.locator('[data-preview-video]').evaluate_all('(videos) => videos.map(video => video.getVideoPlaybackQuality().totalVideoFrames)')
        assert all(last > first for first, last in zip(before, after)), (before, after)
        await page.locator('#motion-toggle').click()
        await expect(page.locator('html')).to_have_attribute('data-theme', 'light')
        await page.wait_for_function("!document.querySelector('.theme-particles')")
        await page.locator('#motion-toggle').click()
        await expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
        await page.wait_for_function("!document.querySelector('.theme-particles')")
        await page.reload()
        await expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
        for width in [1440, 390]:
            await page.set_viewport_size({'width': width, 'height': 900 if width == 1440 else 844})
            for theme in ['dark', 'light']:
                if await page.locator('html').get_attribute('data-theme') != theme:
                    await page.locator('#motion-toggle').click()
                    await page.wait_for_function("!document.querySelector('.theme-particles')")
                await page.evaluate('scrollTo(0, 0)')
                await page.wait_for_timeout(800)
                assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
                await page.screenshot(path=str(OUT / f'home-{width}-{theme}.png'))
                for scene in await page.locator('.scene-depth').all():
                    await scene.scroll_into_view_if_needed()
                    await page.wait_for_timeout(100)
                    assert await page.evaluate('document.documentElement.scrollWidth <= innerWidth')
        await page.locator('[data-zoom]').first.click()
        await expect(page.locator('#screenshot-dialog')).to_be_visible()
        await page.keyboard.press('Escape')
        await expect(page.locator('#screenshot-dialog')).not_to_be_visible()
        await page.locator('.faq-list summary').first.click()
        await expect(page.locator('.faq-list details').first).to_have_attribute('open', '')
        await page.emulate_media(reduced_motion='reduce')
        await page.wait_for_function("document.querySelector('[data-atmosphere-video]').paused")
        await page.wait_for_function("[...document.querySelectorAll('[data-preview-video]')].every(video => video.paused && video.hidden)")
        assert await page.locator('#main').evaluate("node => getComputedStyle(node).filter") == 'none'
        await page.locator('#motion-toggle').click()
        assert await page.locator('.theme-particles').count() == 0
        await page.reload()
        assert await page.locator('.scroll-lens-map').count() == 0
        assert await page.locator('[data-preview-video]:visible').count() == 0
        assert not errors, errors
        report = {'scope': 'local homepage; config fixture, no inference', 'continuous_video_frames': after,
                  'viewports': [1440, 390], 'themes': ['dark', 'light'],
                  'checks': ['four offscreen loops advance', 'theme persistence and particle cleanup',
                             'responsive scenes', 'gallery zoom', 'FAQ', 'reduced motion', 'silent water backdrop', 'single-use handoff with and without consent'], 'page_errors': errors}
        (OUT / 'landing-results.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report))
        await check_handoff(browser, origin, True)
        await check_handoff(browser, origin, False)
        await browser.close()


if __name__ == '__main__':
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT))) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(check_landing(f'http://127.0.0.1:{server.server_port}/'))
        finally:
            server.shutdown()
