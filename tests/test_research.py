"""Research integration against the real queue, mock llama, and bounded reader fixtures."""
import asyncio
from datetime import datetime, timezone
import json
import os
import socket
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx

from backend import research, server


def decision(action, **args):
    return {"action": action, "args": args}


class ResearchIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        asyncio.get_running_loop().set_debug(False)
        self.decisions = []
        self.plans = []
        self.answers = []
        self.thought_calls = []
        self.messages = []
        self.reasoning = False
        self.paused_plan = None
        self.answer_stall = False
        self.answer_closed = asyncio.Event()
        self.started = asyncio.Event()
        self.tokens = ["Verified [Sou", "rce 1] and unverified [SOURCE ", " 99]."]
        real_client = httpx.AsyncClient

        async def llama(request):
            body = json.loads(request.content)
            if request.url.path == "/apply-template":
                self.messages = body["messages"]
                return httpx.Response(200, json={"prompt": json.dumps(body["messages"])})
            if request.url.path == "/tokenize":
                return httpx.Response(200, json={"tokens": [0] * (len(body["content"]) // 4)})
            if request.url.path != "/completion":
                return httpx.Response(404)
            framed = lambda text: f"data: {json.dumps({'content': text, 'stop': False})}\n\n"
            if "</think>" in body["stop"]:
                self.thought_calls.append(body)
                thought = "Check the source." if "you must browse" in self.messages[-1]["content"] else "Synthesize the verified evidence."
                return httpx.Response(200, text=(framed(thought) if self.reasoning else "") + 'data: {"stop":true}\n\n')
            capture = {**body, "messages": self.messages}
            if "json_schema" not in body:
                self.answers.append(capture)
                frames = [framed(text) for text in self.tokens]
                if self.answer_stall:
                    closed = self.answer_closed

                    class StalledAnswer(httpx.AsyncByteStream):
                        async def __aiter__(self):
                            yield frames[0].encode()
                            await asyncio.Event().wait()

                        async def aclose(self):
                            closed.set()

                    return httpx.Response(200, stream=StalledAnswer())
                return httpx.Response(200, text="".join(frames) + 'data: {"stop":true}\n\n')
            self.plans.append(capture)
            self.started.set()
            if self.paused_plan is not None:
                await self.paused_plan.wait()
            chosen = self.decisions.pop(0) if self.decisions else decision("final")
            content = chosen if isinstance(chosen, str) else json.dumps(chosen)
            return httpx.Response(200, text=framed(content) + 'data: {"stop":true}\n\n')

        model_transport = httpx.MockTransport(llama)
        self.client = real_client(transport=httpx.ASGITransport(app=server.app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.enterContext(patch.object(server.httpx, "AsyncClient", lambda **kwargs: real_client(transport=model_transport, **kwargs)))
        self.enterContext(patch.object(server, "manager", server.QueueManager()))
        self.enterContext(patch.object(server, "API_SECRET", ""))
        self.enterContext(patch.dict(os.environ, {"AGENT_WORKSPACE_DIR": "", "AGENT_CHROMIUM": "0"}))
        await self.enterAsyncContext(server.lifespan(server.app))

    async def enqueue(self, question, *, client_id="research", **options):
        payload = {"messages": [{"role": "user", "content": question}], "client_id": client_id,
                   "agent_mode": True, "use_browser": True, "deep_read": True}
        response = await self.client.post("/enqueue", json={**payload, **options})
        self.assertEqual(response.status_code, 200, response.text)
        return response.json()

    async def collect(self, ticket):
        response = await asyncio.wait_for(self.client.get("/stream/" + ticket["job_id"]), 3)
        self.assertEqual(response.status_code, 200)
        return [json.loads(line[6:]) for line in response.text.splitlines() if line.startswith("data: ")]

    async def command(self, ticket, action, **args):
        return await self.client.post(f"/jobs/{ticket['job_id']}/control", json={"action": action, **args})

    async def until(self, condition):
        async with asyncio.timeout(2):
            while not condition():
                await asyncio.sleep(.005)

    async def test_multi_page_loop_filters_sources_and_emits_real_events(self):
        first = "https://docs.example.org/start"
        second = "https://reference.example.net/guide"
        self.reasoning = True
        self.decisions = [decision("web_search", query="project docs reference"), decision("browse_url", target="T2"),
                          decision("browse_url", target="T3")]
        results = [{"title": "Wrong result", "url": "https://other.example.org/", "text": "Search-only snippet"},
                   {"title": "Start", "url": first, "text": "A promising lead"}]
        pages = [research.Page(first, "Start", "First read excerpt", [("Guide", second)]),
                 research.Page(second, "Guide", "Second read excerpt", [])]
        with patch.object(server, "search_web", AsyncMock(return_value=results)) as search, \
             patch.object(research, "browse_page", AsyncMock(side_effect=pages)) as browse:
            ticket = await self.enqueue("Check the project documentation")
            self.assertTrue(ticket["agent_mode"])
            frames = await self.collect(ticket)
        self.assertEqual(frames[-1]["type"], "done")
        self.assertEqual(len(self.plans), 3)
        self.assertEqual(self.plans[0]["n_predict"], server.PLAN_ACTION_TOKENS)
        self.assertEqual([request["n_predict"] for request in self.thought_calls],
                         [server.PLAN_THINK_TOKENS] * 3 + [server.ANSWER_THINK_TOKENS])
        self.assertTrue(all("json_schema" not in request for request in self.thought_calls))
        self.assertTrue(all("Check the source.\n</think>" in request["prompt"] for request in self.plans))
        self.assertEqual(len(self.answers), 1)
        first_actions = [branch["properties"]["action"]["const"] for branch in self.plans[0]["json_schema"]["anyOf"]]
        self.assertEqual(first_actions, ["web_search", "final"])
        second_actions = {branch["properties"]["action"]["const"]: branch["properties"]["args"]
                          for branch in self.plans[1]["json_schema"]["anyOf"]}
        self.assertEqual(set(second_actions["browse_url"]["properties"]["target"]["enum"]), {"T1", "T2"})
        self.assertEqual(second_actions["browse_url"]["required"], ["target"])
        self.assertEqual(search.await_args.kwargs["result_limit"], 4)
        self.assertEqual(search.await_args.args[0], "project docs reference")
        self.assertEqual([call.args[0] for call in browse.await_args_list], [first, second])
        self.assertEqual([frame["kind"] for frame in frames if frame["type"] == "workspace"], ["search", "page", "page"])
        self.assertTrue(any(frame.get("message") == "Following link: Guide" for frame in frames))
        self.assertEqual([(frame.get("step"), frame["content"]) for frame in frames if frame["type"] == "thinking"],
                         [(1, "Check the source."), (2, "Check the source."), (3, "Check the source."),
                          (None, "Synthesize the verified evidence.")])
        self.assertEqual([frame["origin"] for frame in frames if frame.get("phase") == "agent_decision"], ["model"] * 3)
        output = "".join(frame.get("content", "") for frame in frames if frame["type"] == "token")
        self.assertIn("[Source 1]", output)
        self.assertNotIn("99", output)
        self.assertEqual([item["url"] for frame in frames if frame["type"] == "sources" for item in frame["sources"]], [first])
        for request in [*self.plans, *self.answers]:
            self.assertEqual(request["messages"][0], {"role": "system", "content": server.system_policy()})
            self.assertEqual(len(request["messages"]), 2)
            self.assertTrue(request["messages"][-1]["content"].endswith("Check the project documentation"))
            self.assertIs(request["cache_prompt"], True)
            self.assertEqual([request[field] for field in ("temperature", "top_p", "top_k", "repeat_penalty", "presence_penalty")],
                             [0.6, 0.95, 20, 1.05, 1.15])
        self.assertIn("Latest excerpt", self.plans[2]["messages"][-1]["content"])
        context = self.answers[0]["messages"][-1]["content"]
        self.assertIn("Second read excerpt", context)
        self.assertNotIn("Search-only snippet", context)

    async def test_missing_toggle_and_greetings_keep_fast_path(self):
        with patch.object(server, "search_web", AsyncMock()) as search:
            for options in ({"use_browser": False}, {"deep_read": False}, {"agent_mode": False}):
                ticket = await self.enqueue("thank  you!", **options)
                self.assertFalse(ticket["agent_mode"])
                self.assertEqual((await self.collect(ticket))[-1]["type"], "done")
            ticket = await self.enqueue("who is your maker")
            self.assertFalse(ticket["agent_mode"])
            self.assertEqual((await self.collect(ticket))[-1]["type"], "done")
            search.assert_not_awaited()
        self.assertEqual(self.plans, [])

    async def test_fast_direct_chat_skips_thinking_even_for_complex_prompts(self):
        ticket = await self.enqueue("Compare two Python function implementations step by step.", use_browser=False)
        events = await self.collect(ticket)
        self.assertFalse(self.thought_calls)
        self.assertFalse(any(event["type"] == "thinking" for event in events))
        self.assertTrue(any(event["type"] == "token" for event in events))

    async def test_unregistered_tool_target_is_not_fetched(self):
        first = "https://docs.example.org/guide"
        self.decisions = [decision("browse_url", target="T99")]
        page = research.Page(first, "Guide", "Evidence", [])
        with patch.object(research, "browse_page", AsyncMock(return_value=page)) as browse:
            frames = await self.collect(await self.enqueue(f"Inspect {first} and follow related links"))
            self.assertEqual([call.args[0] for call in browse.await_args_list], [first])
        self.assertTrue(any("unavailable or repeated action" in frame.get("message", "") for frame in frames))
        self.assertEqual(next(frame["sources"] for frame in frames if frame["type"] == "sources")[0]["url"], first)

    async def test_bad_model_json_reports_fallback_without_fabricated_note(self):
        first = "https://docs.example.org/guide"
        self.decisions = ["incomplete JSON"]
        with patch.object(research, "browse_page", AsyncMock(return_value=research.Page(first, "Guide", "Evidence", []))):
            frames = await self.collect(await self.enqueue(f"Inspect {first} and follow related links"))
        self.assertFalse(any(frame["type"] == "thinking" for frame in frames))
        self.assertTrue(any(frame.get("origin") == "recovery" for frame in frames))
        self.assertEqual(frames[-1]["type"], "done")

    async def test_model_can_choose_explicit_url_then_finish_early(self):
        url = "https://docs.example.org/guide"
        self.decisions = [decision("browse_url", target="T1"), decision("final")]
        page = research.Page(url, "Guide", "Budget details", [("More", "https://docs.example.org/more")])
        with patch.object(research, "browse_page", AsyncMock(return_value=page)) as browse, \
             patch.object(server, "search_web", AsyncMock()) as search:
            frames = await self.collect(await self.enqueue(f"Summarize {url}"))
            search.assert_not_awaited()
            self.assertEqual(browse.await_args.args[0], url)
            self.assertFalse(browse.await_args.kwargs["allow_chromium"]())
        self.assertEqual(len(self.plans), 2)
        self.assertEqual(len(self.answers), 1)
        self.assertEqual(self.answers[0]["n_predict"], server.AGENT_ANSWER_OUTPUT)
        self.assertIn("Current UTC date:", self.answers[0]["messages"][-1]["content"])
        self.assertIn("T1 provided", self.plans[0]["messages"][-1]["content"])
        self.assertEqual(frames[-1]["type"], "done")

    async def test_takeover_reads_selected_link_and_can_finish(self):
        first = "https://docs.example.org/first"
        second = "https://docs.example.org/second"
        opening = asyncio.Event()
        continue_read = asyncio.Event()
        self.decisions = [decision("browse_url", target="T1")]
        self.tokens = ["The selected capacity is 4096 MB. [Source 2]"]

        async def browse_page(url, *args, **kwargs):
            if url == first:
                opening.set()
                await continue_read.wait()
                return research.Page(first, "First", "First excerpt. " * 70, [])
            return research.Page(second, "Second", "Second excerpt. " * 40 + "The selected capacity is 4096 MB.", [])

        with patch.object(research, "browse_page", AsyncMock(side_effect=browse_page)) as browse:
            ticket = await self.enqueue(f"Inspect {first} or {second}")
            await asyncio.wait_for(opening.wait(), 2)
            job = server.manager.jobs[ticket["job_id"]]
            self.assertEqual((await self.command(ticket, "pause")).status_code, 200)
            continue_read.set()
            await self.until(lambda: job.agent.waiting)
            self.assertEqual((await self.command(ticket, "steer", instruction="Focus on the capacity numbers.")).status_code, 200)
            self.assertEqual((await self.command(ticket, "read", target="T99")).status_code, 400)
            self.assertEqual((await self.command(ticket, "read", target="T2")).status_code, 200)
            await self.until(lambda: job.agent.waiting and len(job.agent.evidence) == 2)
            self.assertEqual((await self.command(ticket, "finish")).status_code, 200)
            frames = await self.collect(ticket)
            self.assertEqual(browse.await_args.args[0], second)
        self.assertEqual([frame["state"] for frame in frames if frame["type"] == "control"],
                         ["running", "paused", "reading", "paused", "closed"])
        self.assertFalse(any(frame["type"] == "thinking" for frame in frames))
        context = self.answers[0]["messages"][-1]["content"]
        self.assertIn("Focus on the capacity numbers", context)
        self.assertIn("selected capacity is 4096 MB", context)
        self.assertIn(2, next(frame["sources_used"] for frame in frames if frame.get("phase") == "context_prepare"))
        cited = next(frame["sources"] for frame in frames if frame["type"] == "sources")
        self.assertEqual([source["url"] for source in cited], [second])

    async def test_cancel_stops_active_tool_and_skips_synthesis(self):
        self.decisions = [decision("browse_url", target="T1")]
        tool_started, tool_cancelled = asyncio.Event(), asyncio.Event()

        async def stalled(*args, **kwargs):
            tool_started.set()
            try:
                await asyncio.Event().wait()
            finally:
                tool_cancelled.set()

        with patch.object(research, "browse_page", stalled):
            ticket = await self.enqueue("Inspect https://docs.example.org/source")
            await asyncio.wait_for(tool_started.wait(), 2)
            self.assertEqual((await self.client.delete("/jobs/" + ticket["job_id"])).status_code, 200)
            await asyncio.wait_for(tool_cancelled.wait(), 2)
            await self.until(lambda: server.manager.active_id is None)
            self.assertEqual(self.answers, [])
        self.assertEqual((await self.collect(await self.enqueue("Hi", client_id="next")))[-1]["type"], "done")

    async def test_tool_and_overall_deadlines_force_final(self):
        async def stalled(*args, **kwargs):
            await asyncio.Event().wait()

        async def plan(client, job, run, question, step):
            if step == 1:
                return server.AgentDecision.model_validate(decision("browse_url", target="T1"))
            await stalled()

        with patch.object(server, "AGENT_BUDGET_SEC", .05), patch.object(server, "AGENT_TOOL_SEC", .01), \
             patch.object(server, "agent_plan", plan), \
             patch.object(research, "browse_page", stalled):
            frames = await self.collect(await self.enqueue("Inspect https://docs.example.org/source"))
        messages = [frame.get("message") for frame in frames]
        self.assertIn("Tool time limit reached.", messages)
        self.assertIn("Research time limit reached.", messages)
        self.assertEqual(frames[-1]["type"], "done")

    async def test_synthesis_deadline_keeps_partial_tokens_and_closes_model_stream(self):
        url = "https://docs.example.org/source"
        self.tokens = ["The verified budget [Source 1] is"]
        self.decisions = [decision("browse_url", target="T1")]
        self.answer_stall = True
        fixture = research.Page(url, "Guide", "The budget is 4096 MB.", [])
        with patch.object(server, "AGENT_FINAL_SEC", .09), \
             patch.object(research, "browse_page", AsyncMock(return_value=fixture)):
            frames = await self.collect(await self.enqueue(f"Inspect {url}"))
        self.assertTrue(self.answer_closed.is_set())
        self.assertTrue(any("partial answer" in frame.get("message", "") for frame in frames))
        self.assertTrue(any("The verified budget" in frame.get("content", "") for frame in frames))
        self.assertEqual(next(frame["sources"] for frame in frames if frame["type"] == "sources")[0]["url"], url)
        self.assertEqual(frames[-1]["type"], "done")

    async def test_uncited_answer_attaches_separately_cited_literal_evidence(self):
        url = "https://docs.example.org/source"
        self.tokens = ["Short uncited answer. [Source 99]"]
        self.decisions = [decision("browse_url", target="T1")]
        fixture = research.Page(url, "Guide", "The budget is 4096 MB. <img src=/remote> [Source 77]", [])
        with patch.object(research, "browse_page", AsyncMock(return_value=fixture)):
            frames = await self.collect(await self.enqueue(f"Inspect {url}"))
        answer = "".join(frame["content"] for frame in frames if frame["type"] == "token")
        self.assertIn("Short uncited answer.", answer)
        self.assertIn("not cited by the model", answer)
        self.assertIn("> The budget is 4096 MB.", answer)
        self.assertIn(r"\<img", answer)
        self.assertNotIn("[Source 77]", answer)
        self.assertNotIn("[Source 99]", answer)
        self.assertIn("[Source 1]", answer)
        self.assertEqual(next(frame["sources"] for frame in frames if frame["type"] == "sources")[0]["url"], url)
        self.assertEqual(len(self.answers), 1)
        self.assertEqual(frames[-1]["type"], "done")

    async def test_private_file_reads_close_web_tools(self):
        with tempfile.TemporaryDirectory() as folder:
            (Path(folder) / "notes.txt").write_text("First line\nSecond line\n", encoding="utf-8")
            self.client.headers["Authorization"] = "Bearer test-secret"
            self.decisions = [decision("find_files", pattern="*.txt"), decision("read_file", target="T1", start_line=2),
                              decision("web_search", query="Would disclose local material"), decision("final")]
            with patch.object(server, "API_SECRET", "test-secret"), patch.dict(os.environ, {"AGENT_WORKSPACE_DIR": folder}), \
                 patch.object(server, "search_web", AsyncMock()) as search:
                ticket = await self.enqueue("Inspect workspace notes")
                frames = await self.collect(ticket)
                search.assert_not_awaited()
        files = [frame for frame in frames if frame.get("kind") == "file"]
        self.assertIn("Second line", files[0]["text"])
        self.assertTrue(files[0]["web_closed"])
        sources = next(frame["sources"] for frame in frames if frame["type"] == "sources")
        self.assertEqual(sources[0]["path"], "notes.txt")
        self.assertEqual(sources[0]["start_line"], 2)


class EvidenceTools(unittest.IsolatedAsyncioTestCase):
    def test_trend_feed_keeps_only_recent_deduplicated_items(self):
        body = b'''<rss><channel><item><title>Lunar garden</title><pubDate>Wed, 9 Dec 2026 06:50:00 -0800</pubDate></item>
        <item><title>lunar garden</title><pubDate>Wed, 9 Dec 2026 15:00:00 +0000</pubDate></item>
        <item><title>Sashiko kit</title><pubDate>Wed, 9 Dec 2026 15:00:00 +0000</pubDate></item>
        <item><title>Outdated trend</title><pubDate>Mon, 7 Dec 2026 15:00:00 +0000</pubDate></item>
        <item><title>Unverified date</title></item></channel></rss>'''
        self.assertEqual(research.trend_feed_items(body, datetime(2026, 12, 9, 15, 15, tzinfo=timezone.utc)),
                         ["Lunar garden", "Sashiko kit"])

    def test_thin_article_retains_real_ranked_items_not_navigation(self):
        document = b'''<html><body><nav><ul><li>Login</li><li>Careers</li></ul></nav><main>
        <p>This ranking summarizes the most searched topics in the current measurement period.</p>
        <h2>Trending topics</h2><table><tbody><tr><td>#</td><td>Topic</td><td>Volume</td></tr>
        <tr><td>1</td><td>Lunar garden</td><td>35,000</td></tr>
        <tr><td>2</td><td>Portable sashiko kit</td><td>24,000</td></tr></tbody></table></main></body></html>'''
        url = research.web_target("https://example.org/trends")
        with patch("trafilatura.extract", return_value="A tracker has a list of current trends.") as extract:
            page = research.parse_page(url, "text/html", document, "utf-8", "so what is trending right now?")
        self.assertTrue(extract.call_args.kwargs["favor_recall"])
        self.assertTrue(extract.call_args.kwargs["include_tables"])
        self.assertTrue(extract.call_args.kwargs["include_formatting"])
        self.assertTrue(page.has_list_items)
        self.assertIn("- 1 | Lunar garden | 35,000", page.text)
        self.assertIn("- 2 | Portable sashiko kit | 24,000", page.text)
        self.assertNotIn("# | Topic | Volume", page.text)
        self.assertNotIn("Careers", page.text)

    def test_trend_tracker_guide_is_not_a_current_ranking(self):
        document = b'''<main><p>This tool helps you find trending hashtags and topics.</p>
        <h2>How to find trending hashtags</h2><ul><li>Look at social signals</li><li>Filter by region</li></ul></main>'''
        page = research.parse_page(research.web_target("https://example.org/tracker"), "text/html", document,
                                   "utf-8", "so what is trending right now?")
        self.assertTrue(page.text)
        self.assertFalse(page.has_list_items)

    async def test_one_shot_reads_two_thin_hits_over_http(self):
        sources = [{"url": f"https://example.org/{number}", "text": "A listicle description", "index": number} for number in range(1, 4)]
        async def inspect(url, question, *, browser_lock, allow_chromium):
            self.assertFalse(allow_chromium())
            return research.Page(url, "Real article", "- A factual item", [])
        with patch.object(research, "browse_page", AsyncMock(side_effect=inspect)) as browse:
            await server.read_pages(sources, "What is trending?")
        self.assertEqual(browse.await_count, 2)
        self.assertEqual([item.get("read_mode") for item in sources], ["article", "article", None])

    def test_research_requires_a_read_when_search_only_found_descriptions(self):
        run = server.AgentRun(None)
        target = run.add_target("page", "Trend rankings", "https://example.org/trends", "search", "A tracker lists recent topics.")
        self.assertTrue(server.pending_thin_lead(run, "What is trending?"))
        run.attempted.add((target.key,))
        self.assertFalse(run.can_read(target))
        self.assertFalse(server.pending_thin_lead(run, "What is trending?"))

    def test_research_does_not_require_browsing_a_substantial_snippet(self):
        run = server.AgentRun(None)
        detail = "The observatory is open Tuesday through Sunday between 10 a.m. and 5 p.m. " * 5
        target = run.add_target("page", "Opening hours", "https://example.org/hours", "search", detail)
        self.assertLessEqual(len(target.view()["snippet"]), 240)
        self.assertFalse(server.pending_thin_lead(run, "What are the observatory hours?"))

    def test_article_lead_precedes_ranked_details_and_noise_is_removed(self):
        url = research.web_target("https://fiction.example.org/strange")
        lead = "Doctor Stephen Strange is a former surgeon who becomes a sorcerer and protects Earth from mystical threats."
        trivia = "A minor cameo appears in another unrelated story with no new character information. " * 35
        body = (f'<main><article><h1>Doctor Strange [ edit ]</h1><p>{lead}[151]</p><p>{trivia}</p>'
                '<p>The Eye of Agamotto is one of the magical objects associated with Doctor Strange [citation needed].</p>'
                '<a href="https://comics.example.net/doctor-strange">Doctor Strange reference</a>'
                '<a href="https://other.example.net/login">Doctor Strange login</a></article></main>')
        page = research.parse_page(url, "text/html", body.encode(), "utf-8", "Research Doctor Strange and the Eye of Agamotto")
        self.assertTrue(page.text.startswith(lead + "\n\n"))
        self.assertIn("Eye of Agamotto", page.text)
        self.assertNotRegex(page.text, r"\[\s*(edit|151|citation needed)\s*\]")
        self.assertEqual(page.links, [("Doctor Strange reference", "https://comics.example.net/doctor-strange")])
        self.assertLessEqual(len(page.text), research.EXCERPT_CHARS)

    def test_architecture_evidence_keeps_both_topology_and_budget(self):
        url = research.web_target("https://gsor56.github.io/openlens/architecture.html?view=overview#topology")
        self.assertEqual(str(url), "https://gsor56.github.io/openlens/architecture/?view=overview")
        document = Path(__file__).resolve().parents[1].joinpath("architecture", "index.html").read_bytes()
        question = f"Inspect {url} and summarize the system topology and resource budget"
        page = research.parse_page(url, "text/html", document, "utf-8", question)
        evidence = server.evidence_block({"index": 1, "text": page.text}, compact_chars=1100).text
        for fact in ("GitHub Pages", "Cloudflare Tunnel", "port 8000", "FIFO queue", "port 8080",
                     "4,096 MB RAM", "1.25 cores", "15,360 MB disk", "no GPU"):
            self.assertIn(fact, evidence)

    async def test_resolution_rejects_mixed_private_and_public_answers(self):
        records = [(socket.AF_INET, socket.SOCK_STREAM, 0, "", (address, 443)) for address in ("8.8.8.8", "127.0.0.1")]
        with patch.object(asyncio.get_running_loop(), "getaddrinfo", AsyncMock(return_value=records)):
            with self.assertRaises(ValueError):
                await research.public_address(research.web_target("https://docs.example.org"))

    async def test_public_fetch_pins_http_and_validates_each_redirect(self):
        requests = []

        def redirect(request):
            requests.append(request)
            return httpx.Response(302, headers={"Location": "http://127.0.0.1/"})

        resolver = AsyncMock(side_effect=["8.8.8.8", ValueError("Not public")])
        async with httpx.AsyncClient(transport=httpx.MockTransport(redirect)) as client:
            with patch.object(research, "public_address", resolver), self.assertRaises(ValueError):
                await research.fetch_public(client, research.web_target("https://docs.example.org/"))
        self.assertEqual(len(requests), 1)
        self.assertEqual(requests[0].url.host, "8.8.8.8")
        self.assertEqual(requests[0].headers["Host"], "docs.example.org")
        self.assertEqual(requests[0].extensions["sni_hostname"], "docs.example.org")
        self.assertEqual(resolver.await_args.args[0].host, "127.0.0.1")

    def test_extraction_ranks_late_evidence_and_returns_internal_links(self):
        document = ("<html><head><title>Project references</title></head><body><article>" +
                    ("<p>" + "Generic introductory material that does not explain the feature. " * 25 + "</p>") * 8 +
                    "<p>Semaphore cancellation protects the queue when a worker receives a shutdown request. "
                    "This paragraph explains how the semaphore is released during cancellation.</p>"
                    "<table><tr><th>Limit</th><th>Value</th></tr><tr><td>Duration</td><td>123 seconds</td></tr></table>"
                    "<a href='/project/docs#anchor'>Semaphore docs</a><a href='https://outside.example.org/'>Offsite</a></article></body></html>")
        page = research.parse_page(research.web_target("https://docs.example.org/start"), "text/html", document.encode(), "utf-8", "semaphore cancellation Duration")
        self.assertIn("Semaphore cancellation", page.text)
        self.assertIn("123 seconds", page.text)
        self.assertLessEqual(len(page.text), research.EXCERPT_CHARS)
        self.assertEqual(page.links, [("Semaphore docs", "https://docs.example.org/project/docs")])

    def test_workspace_rejects_traversal_and_symlinks_and_bounds_line_ranges(self):
        with tempfile.TemporaryDirectory() as parent:
            base = Path(parent).resolve()
            root = base / "workspace"
            root.mkdir()
            (root / "sample.txt").write_text("abc\n" * 300, encoding="utf-8")
            (root / ".secrets.txt").write_text("private", encoding="utf-8")
            (base / "outside.txt").write_text("outside", encoding="utf-8")
            for path in ("../outside.txt", str(base / "outside.txt"), "sample.txt:stream", ".secrets.txt"):
                with self.assertRaises((ValueError, OSError)):
                    research.read_workspace_file(root, path, 1, None)
            try:
                (root / "foreign.txt").symlink_to(base / "outside.txt")
            except OSError:
                pass
            else:
                with self.assertRaises(ValueError):
                    research.read_workspace_file(root, "foreign.txt", 1, None)
            self.assertEqual(research.find_workspace_files(root, "**/*.txt"), ["sample.txt"])
            text, first, last = research.read_workspace_file(root, "sample.txt", 4, 400)
            self.assertEqual((first, last, len(text.splitlines())), (4, 123, 120))
            with patch.dict(os.environ, {"AGENT_WORKSPACE_DIR": str(root)}):
                self.assertIsNone(research.workspace_root(False))
                self.assertEqual(research.workspace_root(True), root)

    def test_github_blob_maps_to_raw_preserving_ref_and_path(self):
        url = research.web_target("https://github.com/owner/project/blob/main/docs/site%20notes.md?plain=1#L14")
        self.assertEqual(str(research.github_raw(url)), "https://raw.githubusercontent.com/owner/project/main/docs/site%20notes.md")
