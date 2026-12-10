"""Capture real OpenLens UI with deterministic, explicitly mocked API responses.

Run from any directory: python scripts/capture_screenshots.py
Requires pip install playwright; python -m playwright install chromium.
No live-model claims: screenshots and report mark fixture data as test previews.
"""
from __future__ import annotations

import asyncio
import functools
import http.server
import json
import os
from pathlib import Path
import shutil
import threading

from playwright.async_api import async_playwright

ROOT = Path(__file__).resolve().parents[1]
QA_DIR = os.getenv("OPENLENS_QA_OUT")
OUT = Path(QA_DIR) if QA_DIR else ROOT / "assets" / "screenshots"
MOCK = "https://openlens-qa.invalid"
ANSWER = """## Small model. Wider perspective.

Web grounding gives a compact model retrieved context it can reference while answering. It does **not** make every answer correct.

1. **Search** for relevant pages.
2. **Read** a small amount of source text.
3. **Answer** with references you can open and verify. [Source 1]

```python
async def answer(question):
    sources = await search(question)
    return await generate(question, sources)
```

Your history stays in this browser. The selected backend still receives your prompts.

*Interface test preview â€” deterministic fixture, not live model output.*
"""


class QuietHandler(http.server.SimpleHTTPRequestHandler):
    def log_message(self, *args):
        pass


async def run():
    OUT.mkdir(parents=True, exist_ok=True)
    server = http.server.ThreadingHTTPServer(
        ("127.0.0.1", 0), functools.partial(QuietHandler, directory=str(ROOT))
    )
    threading.Thread(target=server.serve_forever, daemon=True).start()
    origin = f"http://127.0.0.1:{server.server_port}"
    errors, failures, checks = [], [], []
    counters = {"enqueue": 0, "stream": 0}

    async with async_playwright() as p:
        browser = await p.chromium.launch()
        context = await browser.new_context(viewport={"width": 1440, "height": 900}, device_scale_factor=1)
        await context.add_init_script("localStorage.setItem('openlens.consent.v1', 'qa-fixture');localStorage.setItem('openlens.settings', JSON.stringify({provider:'openlens',endpoint:'https://openlens-qa.invalid',apiKey:'',model:''}));")

        async def mock(route):
            path = route.request.url.removeprefix(MOCK)
            if route.request.method == "OPTIONS":
                await route.fulfill(status=204, headers={"Access-Control-Allow-Origin": "*", "Access-Control-Allow-Headers": "*", "Access-Control-Allow-Methods": "GET,POST,DELETE,OPTIONS"})
            elif path == "/health":
                await route.fulfill(json={"status": "ok", "model_ready": True, "queue_size": 0, "active_jobs": 0, "heavy_load": False, "mode": "full_browser"})
            elif path == "/enqueue":
                counters["enqueue"] += 1
                await route.fulfill(json={"job_id": "qa-ticket", "status": "queued", "position": 1, "estimated_wait_sec": 35, "heavy_load": False})
            elif path.startswith("/stream/"):
                counters["stream"] += 1
                events = [{"type": "queue", "position": 1, "eta_sec": 35, "heavy_load": False}, {"type": "status", "message": "Reading test fixture sourcesâ€¦"}, {"type": "sources", "sources": [{"index": 1, "title": "MDN Â· Server-sent events", "url": "https://developer.mozilla.org/en-US/docs/Web/API/Server-sent_events"}]}]
                events += [{"type": "token", "content": chunk + " "} for chunk in ANSWER.split(" ")]
                events += [{"type": "done"}]
                await route.fulfill(content_type="text/event-stream", body="".join("data: " + json.dumps(e) + "\n\n" for e in events))
            else:
                await route.fulfill(status=404, json={"detail": "Unknown test route"})

        def presence(socket):
            socket.on_message(lambda message: socket.send(json.dumps({"type": "pong"})))

        await context.route(MOCK + "/**", mock)
        await context.route("**/config.json", lambda route: route.fulfill(json={"endpoint": MOCK}))
        await context.route_web_socket("wss://openlens-qa.invalid/ws/presence", presence)
        page = await context.new_page()
        page.on("pageerror", lambda error: errors.append(str(error)))
        page.on("console", lambda message: errors.append(message.text) if message.type == "error" else None)
        page.on("requestfailed", lambda request: failures.append({"url": request.url, "failure": request.failure}))
        await page.goto(origin + "/chat/?qa=1", wait_until="networkidle")
        await page.locator("#prompt").fill("How does browser grounding help a small language model?")
        await page.locator("#send-button").click()
        await page.wait_for_function("document.querySelector('#send-button').getAttribute('aria-label') === 'Send message' && document.querySelector('.message-content')?.textContent.includes('Interface test preview')")
        await page.locator("#messages-scroll").evaluate("el => el.scrollTop = 0")
        await page.screenshot(animations="disabled", path=str(OUT / "hero-chat-desktop.png"))
        assert counters == {"enqueue": 1, "stream": 1}, counters
        assert await page.locator(".source-chip").count() == 1
        assert await page.locator(".copy-code").count() == 1
        checks += ["enqueue/stream integration using routed mock", "source chip rendered", "Markdown code and copy button rendered"]

        await page.set_viewport_size({"width": 1280, "height": 720})
        await page.evaluate("window.OpenLensQA.queue(3,105)")
        await page.screenshot(animations="disabled", path=str(OUT / "queue-heavy-load.png"))
        assert "#3" in await page.locator("#queue-text").inner_text()
        await page.evaluate("document.querySelector('#queue-banner').hidden = true")
        await page.locator("#header-settings").click()
        await page.locator("#endpoint").fill("https://your-openlens-backend.example.com")
        await page.screenshot(animations="disabled", path=str(OUT / "settings-modal.png"))
        await page.locator("[data-close='settings-modal']").click()
        checks += ["queue position displayed", "settings dialog opens and closes"]

        await page.set_viewport_size({"width": 390, "height": 844})
        await page.screenshot(animations="disabled", path=str(OUT / "mobile-chat.png"))
        assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), "Mobile chat overflows"
        checks += ["390px mobile chat has no horizontal overflow"]

        # Landing needs the chat captures to exist before checking its images.
        await page.set_viewport_size({"width": 1440, "height": 900})
        await page.goto(origin + "/", wait_until="networkidle")
        await page.screenshot(animations="disabled", path=str(OUT / "landing-overview.png"))
        for path in ("", "architecture/"):
            await page.goto(origin + "/" + path, wait_until="networkidle")
            await page.locator("img").evaluate_all("images=>Promise.all(images.map(i=>{i.loading='eager';return i.decode().catch(()=>{});}))")
            images = await page.locator("img").evaluate_all("images=>images.map(i=>({src:i.getAttribute('src'),ok:i.complete&&i.naturalWidth>0}))")
            assert all(i["ok"] for i in images), images
            checks.append(path + " image links verified")
            await page.set_viewport_size({"width": 390, "height": 844})
            assert await page.evaluate("document.documentElement.scrollWidth <= innerWidth"), path + " mobile overflow"
            await page.set_viewport_size({"width": 1440, "height": 900})

        # A fresh context must require affirmative consent before sending.
        fresh = await browser.new_context(viewport={"width": 390, "height": 844})
        await fresh.route(MOCK + "/**", mock)
        await fresh.route("**/config.json", lambda route: route.fulfill(json={"endpoint": MOCK}))
        await fresh.route_web_socket("wss://openlens-qa.invalid/ws/presence", presence)
        consent = await fresh.new_page()
        await consent.goto(origin + "/chat/", wait_until="networkidle")
        await consent.locator("#terms-modal").wait_for(state="visible")
        assert await consent.locator("#continue-chat").is_disabled()
        await consent.locator("#accept-terms").check()
        await consent.locator("#continue-chat").click()
        assert await consent.evaluate("Boolean(localStorage.getItem('openlens.consent.v1'))")
        checks += ["fresh-user consent required and persisted"]
        await fresh.close()
        await browser.close()

    server.shutdown()
    if not QA_DIR:
        mirror = ROOT / "docs" / "screenshots"
        mirror.mkdir(parents=True, exist_ok=True)
        for screenshot in OUT.glob("*.png"):
            shutil.copy2(screenshot, mirror / screenshot.name)
    report = {"fixture": "mock API, not live model", "checks": checks, "console_errors": errors, "failed_requests": failures, "screenshots": [p.name for p in OUT.glob("*.png")]}
    ((OUT if QA_DIR else ROOT / "docs") / "UI_QA.json").write_text(json.dumps(report, indent=2), encoding="utf-8")
    print(json.dumps(report, indent=2))
    if errors or failures:
        raise SystemExit("UI QA found console or request errors; inspect docs/UI_QA.json")


if __name__ == "__main__":
    asyncio.run(run())
