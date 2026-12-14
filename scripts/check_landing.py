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


async def check_landing(origin):
    OUT.mkdir(parents=True, exist_ok=True)
    async with async_playwright() as playwright:
        browser = await playwright.chromium.launch(args=['--enable-unsafe-swiftshader'])
        page = await browser.new_page(viewport={'width': 1440, 'height': 1000})
        errors = []
        page.on('pageerror', lambda error: errors.append(str(error)))
        await page.route('**/config.json', lambda route: route.fulfill(json={'endpoints': []}))
        await page.goto(origin)
        await expect(page.locator('video')).to_have_count(4)
        await expect(page.locator('#hero-status')).to_have_count(0)
        await expect(page.locator('[role="tab"]')).to_have_count(0)
        await page.wait_for_function('''() => [...document.querySelectorAll('video')]
            .every(video => video.readyState >= 3 && !video.paused && video.currentTime > 0)''')
        await page.locator('.nav-toggle').click()
        menu = page.locator('.site-menu')
        await page.locator('.menu-topics a').last.wait_for()
        bounds = await menu.bounding_box()
        await page.mouse.move(bounds['x'] + 100, bounds['y'] + 500)
        await page.mouse.wheel(0, 640)
        await page.wait_for_function("document.querySelector('.site-menu').scrollTop > 0")
        await page.keyboard.press('Escape')
        before = await page.locator('video').evaluate_all('(videos) => videos.map(video => video.getVideoPlaybackQuality().totalVideoFrames)')
        await page.wait_for_timeout(1000)
        after = await page.locator('video').evaluate_all('(videos) => videos.map(video => video.getVideoPlaybackQuality().totalVideoFrames)')
        assert all(last > first for first, last in zip(before, after)), (before, after)
        await page.locator('#motion-toggle').click()
        await expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
        await page.wait_for_function("!document.querySelector('.theme-particles')")
        await page.reload()
        await expect(page.locator('html')).to_have_attribute('data-theme', 'dark')
        for width in [1440, 390]:
            await page.set_viewport_size({'width': width, 'height': 1000 if width == 1440 else 844})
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
        await page.wait_for_function("[...document.querySelectorAll('video')].every(video => video.paused && video.hidden)")
        assert await page.locator('#main').evaluate("node => getComputedStyle(node).filter") == 'none'
        await page.locator('#motion-toggle').click()
        assert await page.locator('.theme-particles').count() == 0
        await page.reload()
        assert await page.locator('.scroll-lens-map').count() == 0
        assert await page.locator('video:visible').count() == 0
        assert not errors, errors
        report = {'scope': 'local homepage; config fixture, no inference', 'continuous_video_frames': after,
                  'viewports': [1440, 390], 'themes': ['dark', 'light'],
                  'checks': ['four offscreen loops advance', 'theme persistence and particle cleanup',
                             'responsive scenes', 'gallery zoom', 'FAQ', 'reduced motion'], 'page_errors': errors}
        (OUT / 'landing-results.json').write_text(json.dumps(report, indent=2), encoding='utf-8')
        print(json.dumps(report))
        await browser.close()


if __name__ == '__main__':
    with ThreadingHTTPServer(('127.0.0.1', 0), partial(QuietHandler, directory=str(ROOT))) as server:
        Thread(target=server.serve_forever, daemon=True).start()
        try:
            asyncio.run(check_landing(f'http://127.0.0.1:{server.server_port}/'))
        finally:
            server.shutdown()
