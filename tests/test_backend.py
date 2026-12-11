"""Real ASGI queue/SSE + mock llama HTTP integration. No weights required.

Run: python -m unittest discover -s tests -v
"""
import asyncio
import json
import os
import time
import unittest
from contextlib import asynccontextmanager
from datetime import date
from unittest.mock import AsyncMock, patch

import httpx
from starlette.requests import Request

from backend import research, server


class QueueIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.real_client = httpx.AsyncClient
        self.gate = asyncio.Event()
        self.started = asyncio.Event()
        self.generated = []
        self.active = 0
        self.peak = 0
        self.model_ready = True
        self.model_messages = []
        self.prompt_caching = []
        self.templates = []
        self.token_counts = []
        self.force_token_overflow = False
        self.stall_stream = False
        self.model_stream_closed = asyncio.Event()

        async def llama(request):
            body = json.loads(request.content) if request.content else {}
            if request.url.path == "/health":
                return httpx.Response(200 if self.model_ready else 503, json={"status": "ok" if self.model_ready else "loading"})
            if request.url.path == "/apply-template":
                if not self.model_ready:
                    return httpx.Response(503, json={"error": "model loading"})
                self.templates.append(body["messages"])
                return httpx.Response(200, json={"prompt": json.dumps(body["messages"])})
            if request.url.path == "/tokenize":
                count = server.PROMPT_BUDGET + 1 if self.force_token_overflow else len(body["content"]) // 3
                self.token_counts.append(count)
                return httpx.Response(200, json={"tokens": [0] * count})
            if request.url.path == "/completion":
                messages = self.templates[-1]
                self.model_messages.append(messages)
                self.prompt_caching.append(body.get("cache_prompt"))
                self.active += 1
                self.peak = max(self.peak, self.active)
                query = messages[-1]["content"]
                self.generated.append(query)
                self.started.set()
                if self.stall_stream:
                    closed = self.model_stream_closed

                    class ModelStream(httpx.AsyncByteStream):
                        async def __aiter__(self):
                            yield b'data: {"content":"First token","stop":false}\n\n'
                            await asyncio.Event().wait()

                        async def aclose(self):
                            closed.set()

                    return httpx.Response(200, stream=ModelStream())
                await self.gate.wait()
                self.active -= 1
                event = {"content": "Answer for " + query, "stop": False}
                data = "data: " + json.dumps(event) + "\n\ndata: [DONE]\n\n"
                return httpx.Response(200, text=data, headers={"Content-Type": "text/event-stream"})
            return httpx.Response(404)

        transport = httpx.MockTransport(llama)
        self.network = patch.object(server.httpx, "AsyncClient", lambda **kwargs: self.real_client(transport=transport, **kwargs))
        self.network.start()
        self.old_manager = server.manager
        server.manager = server.QueueManager()
        self.old_secret = server.API_SECRET
        server.API_SECRET = ""
        self.life = server.lifespan(server.app)
        await self.life.__aenter__()
        self.client = self.real_client(transport=httpx.ASGITransport(app=server.app), base_url="http://test")

    async def asyncTearDown(self):
        self.gate.set()
        await self.client.aclose()
        await self.life.__aexit__(None, None, None)
        server.manager = self.old_manager
        server.API_SECRET = self.old_secret
        self.network.stop()

    def payload(self, number):
        return {"messages": [{"role": "user", "content": "question-" + str(number)}],
                "client_id": "client-" + str(number), "use_browser": False, "deep_read": False}

    @asynccontextmanager
    async def open_socket(self, ticket, origin=None):
        inbound, outbound = asyncio.Queue(), asyncio.Queue()
        scope = {"type": "websocket", "scheme": "wss", "path": "/ws/" + ticket, "query_string": b"",
                 "headers": [] if origin is None else [(b"origin", origin.encode())]}
        task = asyncio.create_task(server.app(scope, inbound.get, outbound.put))
        inbound.put_nowait({"type": "websocket.connect"})

        def send(message):
            inbound.put_nowait({"type": "websocket.receive", "text": json.dumps(message)})

        async def receive():
            return await asyncio.wait_for(outbound.get(), timeout=3)

        try:
            yield send, receive
        finally:
            inbound.put_nowait({"type": "websocket.disconnect", "code": 1000})
            await asyncio.wait_for(task, timeout=3)

    async def test_websocket_leases_ticket_and_disconnect_closes_model_stream(self):
        self.stall_stream = True
        ticket = (await self.client.post("/enqueue", json=self.payload(82))).json()
        self.assertTrue(ticket["websocket"])
        key = ticket["job_id"]
        async with self.open_socket(key) as (send, receive):
            self.assertEqual((await receive())["type"], "websocket.accept")
            send({"type": "auth", "key": ""})
            self.assertEqual(json.loads((await receive())["text"]), {"type": "ready"})
            send({"type": "start"})
            async with asyncio.timeout(3):
                while (event := json.loads((await receive())["text"]))["type"] != "token":
                    pass
            self.assertEqual(event["content"], "First token")
            self.assertEqual((await self.client.get("/events/" + key)).status_code, 409)
        await asyncio.wait_for(self.model_stream_closed.wait(), timeout=3)
        self.assertNotIn(key, server.manager.jobs)

    async def test_websocket_checks_origin_and_secret_without_claiming_fallback(self):
        with patch.object(server, "API_SECRET", "fixture-secret"), patch.object(server, "origins", ["https://allowed.example"]):
            headers = {"Authorization": "Bearer fixture-secret"}
            key = (await self.client.post("/enqueue", json=self.payload(83), headers=headers)).json()["job_id"]
            async with self.open_socket(key, "https://untrusted.example") as (_, receive):
                self.assertEqual((await receive())["type"], "websocket.close")
            async with self.open_socket(key, "https://allowed.example") as (send, receive):
                self.assertEqual((await receive())["type"], "websocket.accept")
                send({"type": "auth", "key": "wrong"})
                self.assertEqual((await receive())["code"], 1008)
            async with self.open_socket(key, "https://allowed.example") as (send, receive):
                self.assertEqual((await receive())["type"], "websocket.accept")
                send({"type": "auth", "key": "fixture-secret"})
                self.assertEqual(json.loads((await receive())["text"])["type"], "ready")
            self.gate.set()
            self.assertEqual((await self.client.get("/events/" + key, headers=headers)).status_code, 200)

    async def test_ten_clients_fifo_tokens_heavy_load_and_cleanup(self):
        first = await self.client.post("/enqueue", json=self.payload(0))
        self.assertEqual(first.status_code, 200)
        await asyncio.wait_for(self.started.wait(), timeout=2)
        tickets = [first.json()]
        for number in range(1, 10):
            response = await self.client.post("/enqueue", json=self.payload(number))
            self.assertEqual(response.status_code, 200)
            tickets.append(response.json())
        self.assertTrue(tickets[-1]["heavy_load"])
        health = (await self.client.get("/health")).json()
        self.assertEqual(health["queue_size"], 9)
        self.assertEqual(health["mode"], "fast_search")
        self.assertEqual((await self.client.post("/enqueue", json=self.payload(0))).status_code, 429)
        self.assertEqual((await self.client.post("/enqueue", json=self.payload(10))).status_code, 429)
        self.gate.set()
        responses = await asyncio.gather(*(self.client.get("/stream/" + t["job_id"]) for t in tickets))
        for number, response in enumerate(responses):
            events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
            self.assertTrue(any(e.get("content") == "Answer for question-" + str(number) for e in events))
            self.assertEqual(events[-1]["type"], "done")
        self.assertEqual(self.generated, ["question-" + str(i) for i in range(10)])
        self.assertEqual(self.peak, 1)
        self.assertEqual(len(server.manager.jobs), 0)
        self.assertEqual(len(server.manager.pending), 0)

    async def test_heartbeat_auth_and_request_validation(self):
        server.API_SECRET = "test-secret"
        self.assertEqual((await self.client.post("/enqueue", json=self.payload(0))).status_code, 401)
        headers = {"Authorization": "Bearer test-secret"}
        first = (await self.client.post("/enqueue", json=self.payload(0), headers=headers)).json()
        await self.started.wait()
        second = (await self.client.post("/enqueue", json=self.payload(1), headers=headers)).json()
        self.assertEqual((await self.client.get("/stream/" + second["job_id"])).status_code, 401)
        heartbeat_seen = asyncio.Event()
        original_position = server.manager.position
        def observe_heartbeat(job):
            position = original_position(job)
            heartbeat_seen.set()
            return position
        with patch.object(server, "HEARTBEAT", 0.02), patch.object(server.manager, "position", observe_heartbeat):
            task = asyncio.create_task(self.client.get("/stream/" + second["job_id"], headers=headers))
            # Wait for the actual heartbeat path, not a wall-clock scheduling
            # guess that becomes flaky while browsers/builds saturate the CPU.
            await asyncio.wait_for(heartbeat_seen.wait(), timeout=10)
            self.gate.set()
            response = await task
        events = [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]
        self.assertTrue(any(event["type"] == "queue" and event["position"] == 1 for event in events), events)
        self.assertEqual(events[-1]["type"], "done")
        invalid = self.payload(3)
        invalid["temperature"] = 0.9
        self.assertEqual((await self.client.post("/enqueue", json=invalid, headers=headers)).status_code, 422)
        await self.client.delete("/jobs/" + first["job_id"], headers=headers)

    async def test_cancel_queued_job_does_not_run_it(self):
        first = (await self.client.post("/enqueue", json=self.payload(0))).json()
        await self.started.wait()
        second = (await self.client.post("/enqueue", json=self.payload(1))).json()
        self.assertEqual((await self.client.delete("/jobs/" + second["job_id"])).status_code, 200)
        self.gate.set()
        await self.client.get("/stream/" + first["job_id"])
        await asyncio.sleep(0)
        self.assertEqual(self.generated, ["question-0"])
        self.assertEqual((await self.client.get("/stream/" + second["job_id"])).status_code, 404)

    async def test_private_and_credential_urls_are_rejected(self):
        for url in ["file:///etc/passwd", "http://127.0.0.1/", "http://[::1]/", "http://169.254.169.254/", "http://user:pass@example.com", "https://example.com:8080/"]:
            self.assertFalse(await server.public_url(url), url)

    async def test_active_cancellation_releases_worker_for_next_client(self):
        first = (await self.client.post("/enqueue", json=self.payload(0))).json()
        await self.started.wait()
        second = (await self.client.post("/enqueue", json=self.payload(1))).json()
        await self.client.delete("/jobs/" + first["job_id"])
        self.gate.set()
        result = await asyncio.wait_for(self.client.get("/stream/" + second["job_id"]), timeout=2)
        self.assertIn('"type": "done"', result.text)
        self.assertEqual(self.generated, ["question-0", "question-1"])
        self.assertEqual(len(server.manager.jobs), 0)

    async def test_context_is_trimmed_using_actual_token_endpoint(self):
        history = [{"role": "user", "content": "old history " * 1000},
                   {"role": "assistant", "content": "old answer " * 1000},
                   {"role": "user", "content": "recent question"},
                   {"role": "assistant", "content": "recent answer"},
                   {"role": "user", "content": "new query"}]
        context = "Current UTC date: 2026-12-09."
        keep = server.PromptBlock("[Source 2] useful excerpt", {"index": 2})
        drop = server.PromptBlock("excess evidence " * 1000, {"index": 1})
        async with server.httpx.AsyncClient() as client:
            trimmed, sources, prompt = await server.fit_context(client, history, context, (drop, keep))
        self.assertEqual(self.templates, [trimmed])
        self.assertEqual(len(self.token_counts), 1)
        self.assertLessEqual(self.token_counts[0], server.PROMPT_BUDGET)
        self.assertEqual(trimmed[0], {"role": "system", "content": server.system_policy()})
        self.assertEqual(trimmed[1:3], history[2:4])
        self.assertEqual(trimmed[-1], {"role": "user", "content": f"<evidence>\n{context}\n{keep.text}\n</evidence>\n\nQuestion: new query"})
        self.assertEqual(sources, [{"index": 2}])

    async def test_dense_context_retries_once_without_truncating_system_or_breaking_evidence(self):
        question = "高密度文字" * 800
        context = "Current UTC date: 2026-12-09."
        block = server.PromptBlock("[Source 1] useful excerpt", {"index": 1})
        async with server.httpx.AsyncClient() as client:
            trimmed, sources, prompt = await server.fit_context(client, [{"role": "user", "content": question}], context, (block,))
        self.assertEqual(len(self.templates), 2)
        self.assertEqual(len(self.token_counts), 2)
        self.assertGreater(self.token_counts[0], server.PROMPT_BUDGET)
        self.assertLessEqual(self.token_counts[1], server.PROMPT_BUDGET)
        self.assertEqual(self.templates[0][0], trimmed[0])
        self.assertEqual(len(trimmed), 2)
        evidence, supplied_question = trimmed[-1]["content"].split("\n\nQuestion: ", 1)
        self.assertEqual(evidence, f"<evidence>\n{context}\n{block.text}\n</evidence>")
        self.assertTrue(supplied_question and question.startswith(supplied_question))
        self.assertEqual(sources, [{"index": 1}])

    async def test_second_token_overflow_never_starts_generation(self):
        self.force_token_overflow = True
        self.gate.set()
        ticket = (await self.client.post("/enqueue", json=self.payload(0))).json()
        response = await self.client.get("/stream/" + ticket["job_id"])
        self.assertIn('"type": "error"', response.text)
        self.assertEqual(len(self.templates), 2)
        self.assertEqual(len(self.token_counts), 2)
        self.assertEqual(self.generated, [])

    async def test_chat_preflights_advertise_a_day_without_widening_origins(self):
        if not server.origins:
            self.skipTest("No CORS origins configured.")
        origin = "https://gsor56.github.io" if "*" in server.origins else server.origins[0]
        for path, method in (("/enqueue", "POST"), ("/stream/sample", "GET"), ("/jobs/sample/control", "POST")):
            with self.subTest(path=path):
                response = await self.client.options(path, headers={"Origin": origin, "Access-Control-Request-Method": method,
                                                                     "Access-Control-Request-Headers": "authorization,content-type"})
                self.assertEqual(response.status_code, 200)
                self.assertEqual(response.headers["Access-Control-Max-Age"], "86400")
                self.assertEqual(response.headers["Access-Control-Allow-Origin"], "*" if "*" in server.origins else origin)
                self.assertNotIn("Access-Control-Allow-Credentials", response.headers)
        if "*" not in server.origins:
            response = await self.client.options("/enqueue", headers={"Origin": "https://denied.example.invalid",
                                                                      "Access-Control-Request-Method": "POST"})
            self.assertNotIn("Access-Control-Allow-Origin", response.headers)

    async def test_public_domain_can_discover_and_enqueue_by_default(self):
        if "ALLOWED_ORIGINS" in os.environ or "CORS_ORIGINS" in os.environ:
            self.skipTest("Default origins are overridden by this environment.")
        headers = {"Origin": "https://openlens.cv"}
        health = await self.client.get("/health", headers=headers)
        self.assertEqual(health.headers["Access-Control-Allow-Origin"], headers["Origin"])
        preflight = await self.client.options("/enqueue", headers={**headers,
            "Access-Control-Request-Method": "POST", "Access-Control-Request-Headers": "content-type"})
        self.assertEqual(preflight.status_code, 200)
        self.assertEqual(preflight.headers["Access-Control-Allow-Origin"], headers["Origin"])

    async def test_unavailable_model_emits_error_without_invented_tokens(self):
        self.model_ready = False
        health = (await self.client.get("/health")).json()
        self.assertEqual(health["status"], "degraded")
        self.assertFalse(health["model_ready"])
        queued = await self.client.post("/enqueue", json=self.payload(0))
        self.assertEqual(queued.status_code, 200)
        result = await self.client.get("/stream/" + queued.json()["job_id"])
        events = [json.loads(line[6:]) for line in result.text.splitlines() if line.startswith("data: ")]
        self.assertEqual(events[-1]["type"], "error")
        self.assertFalse(any(event["type"] == "token" for event in events))
        self.assertEqual(len(server.manager.jobs), 0)

    async def test_body_limit_includes_chunked_requests(self):
        async def chunks():
            yield b'{"messages":'
            yield b' ' * 25000
        result = await self.client.post("/enqueue", content=chunks(), headers={"Content-Type": "application/json"})
        self.assertEqual(result.status_code, 413)

    async def test_cf_address_requires_explicit_trust_and_loopback(self):
        def request(address):
            return Request({"type": "http", "client": (address, 1234),
                            "headers": [(b"cf-connecting-ip", b"8.8.8.8"),
                                        (b"x-forwarded-for", b"9.9.9.9")]})
        with patch.object(server, "TRUST_CLOUDFLARE_HEADERS", False):
            self.assertEqual(server.client_address(request("127.0.0.1")), "127.0.0.1")
        with patch.object(server, "TRUST_CLOUDFLARE_HEADERS", True):
            self.assertEqual(server.client_address(request("127.0.0.1")), "8.8.8.8")
            self.assertEqual(server.client_address(request("1.1.1.1")), "1.1.1.1")

    async def test_actual_heavy_load_skips_chromium(self):
        first = (await self.client.post("/enqueue", json=self.payload(0))).json()
        await self.started.wait()
        sources = [{"index": 1, "title": "Example", "url": "https://example.com/", "text": "Grounded text."}]
        with patch.object(server, "search_web", AsyncMock(return_value=sources)), patch.object(server, "read_pages", AsyncMock()) as reader:
            tickets = []
            for number in range(1, 9):
                payload = self.payload(number)
                # First queued browser request begins with 7 pending: must shed.
                payload.update(use_browser=(number == 1), deep_read=True)
                tickets.append((await self.client.post("/enqueue", json=payload)).json())
            self.gate.set()
            responses = await asyncio.gather(*(self.client.get("/stream/" + ticket["job_id"]) for ticket in [first] + tickets))
            self.assertIn("Heavy load: using search excerpts", responses[1].text)
            reader.assert_not_awaited()

    async def test_ddg_failure_uses_declared_search_fallback_and_filters_sources(self):
        import ddgs
        called = []
        class Search:
            def __init__(self, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def text(self, query, **kwargs):
                called.append(kwargs["backend"])
                if kwargs["backend"] == "duckduckgo":
                    raise RuntimeError("Search blocked")
                return [{"href": "http://127.0.0.1/", "title": "Blocked", "body": "private"},
                        {"href": "https://example.com/", "title": "Example", "body": "public"},
                        {"href": "https://example.com/", "title": "Duplicate", "body": "public"}]
        job = server.Job("test", "owner", "ip", server.EnqueueRequest(**self.payload(0)))
        async def allowed(url):
            return url == "https://example.com/"
        with patch.object(ddgs, "DDGS", Search), patch.object(server, "public_url", allowed):
            result = await server.search_web("query", job)
        self.assertEqual(called, ["duckduckgo", "yahoo,wikipedia"])
        self.assertEqual(len(result), 1)
        self.assertEqual(result[0]["url"], "https://example.com/")
        self.assertIn("Yahoo/Wikipedia", (await job.events.get())["message"])

    async def test_both_search_engines_fail_without_fabricated_sources(self):
        import ddgs
        class Search:
            def __init__(self, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def text(self, *args, **kwargs):
                raise RuntimeError("Unavailable")
        with patch.object(ddgs, "DDGS", Search):
            self.assertEqual(await server.search_web("query"), [])

    async def test_default_query_prepare_does_not_call_model(self):
        query = "This is a long question that should not trigger another model inference before search"
        with patch.object(server, "QUERY_REWRITE", False):
            client = AsyncMock()
            prepared = await server.rewrite_query(client, query)
        self.assertEqual(prepared, query)
        client.post.assert_not_awaited()
        payload = self.payload(0)
        del payload["deep_read"]
        self.assertFalse(server.EnqueueRequest(**payload).deep_read)

    async def test_primary_timeout_falls_back_without_waiting_for_stalled_thread(self):
        import ddgs
        calls = []
        class Search:
            def __init__(self, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def text(self, query, **kwargs):
                calls.append(kwargs["backend"])
                if kwargs["backend"] == "duckduckgo":
                    time.sleep(0.15)
                    return []
                return [{"href": "https://example.com/", "title": "Example", "body": "a" * 5000}]
        with patch.object(ddgs, "DDGS", Search), patch.object(server, "public_url", AsyncMock(return_value=True)), patch.object(server, "SEARCH_PRIMARY_SEC", 0.01):
            results = await server.search_web("query")
        self.assertEqual(calls, ["duckduckgo", "yahoo,wikipedia"])
        self.assertEqual(len(results[0]["text"]), server.SNIPPET_CHARS)
        self.assertEqual(results[0]["read_mode"], "search_excerpt")

    async def test_total_search_budget_bounds_dns_and_keeps_no_unsafe_sources(self):
        import ddgs
        class Search:
            def __init__(self, **kwargs):
                pass
            def __enter__(self):
                return self
            def __exit__(self, *args):
                pass
            def text(self, *args, **kwargs):
                return [{"href": "https://example.com/", "title": "Example", "body": "text"}]
        cancelled = asyncio.Event()
        entered_dns = asyncio.Event()
        async def stalled_dns(url):
            entered_dns.set()
            try:
                await asyncio.sleep(5)
            finally:
                cancelled.set()
        began = time.monotonic()
        with patch.object(ddgs, "DDGS", Search), patch.object(server, "public_url", stalled_dns), patch.object(server, "SEARCH_BUDGET_SEC", 0.2):
            self.assertEqual(await server.search_web("query"), [])
        # If an overloaded event loop consumed the whole budget before DNS
        # started, it correctly skips DNS rather than needing cancellation.
        if entered_dns.is_set():
            self.assertTrue(cancelled.is_set())
        self.assertLess(time.monotonic() - began, 2)

    async def test_current_trends_synthesizes_ranked_items_instead_of_tracker_copy(self):
        self.gate.set()
        payload = self.payload(0)
        payload.update(use_browser=True, deep_read=True)
        payload["messages"][0]["content"] = "What trending topics are people looking for today?"
        tracker = {"index": 1, "url": "https://example.org/tracker", "title": "Tracker", "text": "A list of trends"}
        ranking = {"index": 2, "url": "https://example.org/ranking", "title": "Ranking", "text": "Top topics"}

        async def browse(url, question, **kwargs):
            if url == tracker["url"]:
                return research.Page(url, "Tracker", "Filter by region", [])
            return research.Page(url, "Ranking", "- Lunar garden\n- Portable sashiko kit", [], has_list_items=True)

        with patch.object(server, "search_web", AsyncMock(return_value=[tracker, ranking])), patch.object(research, "browse_page", browse):
            ticket = (await self.client.post("/enqueue", json=payload)).json()
            result = await self.client.get("/stream/" + ticket["job_id"])
        events = [json.loads(line[6:]) for line in result.text.splitlines() if line.startswith("data: ")]
        self.assertEqual(next(event for event in events if event.get("phase") == "browser_read")["article_count"], 2)
        self.assertEqual([item["index"] for item in next(event for event in events if event["type"] == "sources")["sources"]], [2])
        self.assertIn("Lunar garden", self.model_messages[-1][-1]["content"])
        self.assertNotIn("Filter by region", self.model_messages[-1][-1]["content"])

    async def test_current_trends_falls_back_to_the_feed_or_reports_no_verification(self):
        self.gate.set()
        payload = self.payload(0)
        payload.update(use_browser=True, deep_read=True)
        payload["messages"][0]["content"] = "so what is trending right now?"
        page = research.Page(research.GOOGLE_TRENDS_US, "Google Trends · United States",
                             "Trending Google searches in the United States\n- Lunar garden\n- Sashiko kit",
                             [], "web_text", has_list_items=True)
        with patch.object(server, "search_web", AsyncMock(return_value=[])), patch.object(
                research, "google_trend_feed", AsyncMock(side_effect=[None, page])) as fallback:
            empty = (await self.client.post("/enqueue", json=payload)).json()
            empty_stream = await self.client.get("/stream/" + empty["job_id"])
            self.assertIn("couldn't verify current trends", empty_stream.text)
            self.assertFalse(self.model_messages)
            result = (await self.client.post("/enqueue", json=payload)).json()
            result_stream = await self.client.get("/stream/" + result["job_id"])
        self.assertEqual(fallback.await_count, 2)
        self.assertIn(research.GOOGLE_TRENDS_US, result_stream.text)
        self.assertIn("- Lunar garden\\n- Sashiko kit", result_stream.text)
        self.assertIn("Trending Google searches in the United States", result_stream.text)
        self.assertFalse(self.model_messages)

    async def test_browser_timeout_closes_attempt_then_streams_real_snippets(self):
        self.gate.set()
        payload = self.payload(0)
        payload.update(use_browser=True, deep_read=True)
        sources = [{"index": 1, "title": "Example", "url": "https://example.com/", "text": "real snippet", "read_mode": "search_excerpt"}]
        cancelled = asyncio.Event()
        async def stalled_browser(results, question, *, chromium=False):
            try:
                await asyncio.sleep(5)
            finally:
                cancelled.set()
        with patch.object(server, "search_web", AsyncMock(return_value=sources)), patch.object(server, "read_pages", stalled_browser), patch.object(server, "BROWSER_BUDGET_SEC", 0.02), patch.dict(server.os.environ, {"BROWSER_AVAILABLE": "1"}):
            ticket = (await self.client.post("/enqueue", json=payload)).json()
            result = await self.client.get("/stream/" + ticket["job_id"])
        self.assertTrue(cancelled.is_set())
        events = [json.loads(line[6:]) for line in result.text.splitlines() if line.startswith("data: ")]
        self.assertTrue(any("using search excerpts" in event.get("message", "") for event in events))
        source_event = next(event for event in events if event["type"] == "sources")
        self.assertEqual(source_event["sources"][0]["read_mode"], "search_excerpt")
        self.assertTrue(any(event.get("phase") == "browser_read" and event["article_count"] == 0 for event in events))
        self.assertTrue(any(event.get("phase") == "first_token" and event["duration_ms"] >= 0 for event in events))
        self.assertEqual(events[-1]["type"], "done")

    async def test_conversation_identity_and_code_bypass_search_without_fake_citations(self):
        self.gate.set()
        with patch.object(server, "search_web", AsyncMock()) as search:
            for number, question in enumerate(["hi", "Got it!", "sounds good", "who is your maker", "who trained you", "what model are you?",
                                               "can you write html?", "do you hallucinate?", "What is 2 + 2?", "7 − 4",
                                               "Calculate 40 percent of 12", "Write source code for a Python sorting function."]):
                payload = self.payload(number)
                payload.update(messages=[{"role": "user", "content": question}], use_browser=True)
                ticket = (await self.client.post("/enqueue", json=payload)).json()
                response = await self.client.get("/stream/" + ticket["job_id"])
                self.assertIn('"search_skipped": true', response.text)
                policy = self.model_messages[-1][0]["content"]
                self.assertIn("Alibaba Cloud", policy)
                self.assertIn("gsor56", policy)
                self.assertIn("Qwen3-1.7B", policy)
                self.assertEqual(len(self.model_messages[-1]), 2)
                self.assertNotIn("OpenLens context", response.text)
                self.assertEqual(self.model_messages[-1][-1]["content"], question)
                self.assertIs(self.prompt_caching[-1], True)
            search.assert_not_awaited()

    async def test_explicit_current_or_source_requests_override_skip_route(self):
        for question in ["What model are you? Search sources.", "Write Python using the latest library release",
                         "hi, what is today's weather?", "What is NASA?", "How far is the moon?",
                         "Calculate 2+2 and cite a source", "Explain the Python code at https://docs.example.org"]:
            self.assertTrue(server.needs_search(question), question)

    async def test_search_query_omits_citation_instructions_without_extra_inference(self):
        client = AsyncMock()
        with patch.object(server, "QUERY_REWRITE", False):
            query = await server.rewrite_query(client, "What is NASA? Cite source.")
            self.assertEqual(query, "NASA")
            query = await server.rewrite_query(client, "Search the web for NASA Artemis. Include sources.")
            self.assertEqual(query, "NASA Artemis.")
        client.post.assert_not_awaited()

    async def open_live_sse(self, job_id):
        incoming, outgoing = asyncio.Queue(), asyncio.Queue()
        incoming.put_nowait({"type": "http.request", "body": b"", "more_body": False})
        path = f"/stream/{job_id}"
        scope = {"type": "http", "asgi": {"version": "3.0", "spec_version": "2.3"},
                 "http_version": "1.1", "method": "GET", "scheme": "http", "path": path,
                 "raw_path": path.encode(), "query_string": b"", "root_path": "", "headers": [],
                 "client": ("127.0.0.1", 100), "server": ("test", 80)}
        task = asyncio.create_task(server.app(scope, incoming.get, outgoing.put))
        self.addAsyncCleanup(self.close_live_sse, incoming, task)
        return incoming, outgoing, task

    async def close_live_sse(self, incoming, task):
        if not task.done():
            incoming.put_nowait({"type": "http.disconnect"})
        await asyncio.wait_for(task, 2)

    async def test_sse_flushes_keepalive_and_live_token_then_disconnect_closes_llama(self):
        self.stall_stream = True
        ticket = (await self.client.post("/enqueue", json=self.payload(1))).json()
        incoming, outgoing, response = await self.open_live_sse(ticket["job_id"])
        async with asyncio.timeout(2):
            headers = dict((await outgoing.get())["headers"])
            self.assertEqual(headers[b"cache-control"], b"no-cache, no-transform")
            self.assertEqual(headers[b"x-accel-buffering"], b"no")
            self.assertEqual(headers[b"connection"], b"keep-alive")
            self.assertTrue((await outgoing.get())["body"].startswith(b": openlens "))
            while b"First token" not in (await outgoing.get()).get("body", b""):
                pass
            self.assertFalse(self.model_stream_closed.is_set())
            self.assertFalse(response.done())
            await self.close_live_sse(incoming, response)
            await self.model_stream_closed.wait()
        self.assertIsNone(server.manager.active_id)

    async def test_poll_windows_arrive_while_generation_is_active_and_delete_closes_llama(self):
        self.stall_stream = True
        ticket = (await self.client.post("/enqueue", json=self.payload(2))).json()
        path = "/events/" + ticket["job_id"]
        async with asyncio.timeout(2):
            while True:
                packet = (await self.client.get(path)).json()
                self.assertFalse(packet["closed"])
                if any(event.get("content") == "First token" for event in packet["events"]):
                    break
            self.assertEqual((await self.client.get("/stream/" + ticket["job_id"])).status_code, 409)
            self.assertEqual((await self.client.delete("/jobs/" + ticket["job_id"])).status_code, 200)
            self.assertTrue(self.model_stream_closed.is_set())
            self.assertEqual((await self.client.get(path)).status_code, 404)

    async def test_browser_conversation_count_preserves_limit_with_trimmed_history(self):
        with patch.object(server, "MAX_CONVERSATION_MESSAGES", 4):
            self.assertEqual((await self.client.get("/health")).json()["max_conversation_messages"], 4)
            rejected = await self.client.post("/enqueue", json={**self.payload(1), "conversation_messages": 5})
            self.assertEqual(rejected.status_code, 422)
            self.assertIn("Start a new conversation", rejected.text)
            accepted = await self.client.post("/enqueue", json={**self.payload(1), "conversation_messages": 3})
            self.assertEqual(accepted.status_code, 200)

    async def test_latest_python_is_quoted_from_official_release_without_model_or_ddgs(self):
        release_page = '<h1 class="page-title">Python 3.15.3</h1><p><strong>Release date:</strong> Dec. 8, 2026</p>'
        address = httpx.URL("https://www.python.org/downloads/release/python-3153/")
        release = research.parse_python_release(address, release_page, date(2026, 12, 9))
        self.assertIsNotNone(release)
        self.assertIsNone(research.parse_python_release(address, release_page, date(2026, 12, 7)))
        self.assertIsNone(research.parse_python_release(address.copy_with(host="example.org"), release_page, date(2026, 12, 9)))
        payload = self.payload(1)
        payload.update(messages=[{"role": "user", "content": "What is the latest stable Python release?"}], use_browser=True)
        with patch.object(research, "python_latest_release", AsyncMock(return_value=[release])) as official, \
             patch.object(server, "search_providers", AsyncMock()) as ddgs, \
             patch.object(server, "utc_date", return_value=date(2026, 12, 9)):
            ticket = (await self.client.post("/enqueue", json=payload)).json()
            result = await self.client.get("/stream/" + ticket["job_id"])
        official.assert_awaited_once_with(date(2026, 12, 9))
        ddgs.assert_not_awaited()
        self.assertIn("3.15.3, released on 2026-12-08. [Source 1]", result.text)
        self.assertIn(str(address), result.text)
        self.assertEqual(self.generated, [])

    async def test_latest_version_with_zero_sources_does_not_invoke_model(self):
        payload = self.payload(1)
        payload.update(messages=[{"role": "user", "content": "What is the latest stable Django release?"}], use_browser=True)
        with patch.object(server, "search_web", AsyncMock(return_value=[])):
            ticket = (await self.client.post("/enqueue", json=payload)).json()
            result = await self.client.get("/stream/" + ticket["job_id"])
        self.assertIn("couldn't verify the latest version", result.text)
        self.assertNotIn("[Source", result.text)
        self.assertEqual(self.generated, [])


if __name__ == "__main__":
    unittest.main()
