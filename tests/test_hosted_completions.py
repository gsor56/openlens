import json
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from backend import nvidia, server


def stream(*choices):
    frames = ["data: " + json.dumps({"choices": [choice]}) for choice in choices]
    return httpx.Response(200, headers={"Content-Type": "text/event-stream"}, text="\n\n".join([*frames, "data: [DONE]", ""]))


def completion(delta, finish=None):
    return {"delta": delta, "finish_reason": finish}


class HostedCompletions(unittest.IsolatedAsyncioTestCase):
    async def test_research_implementation_survives_empty_search_and_kimi_disconnect(self):
        for selection in ("nvidia:moonshotai/kimi-k3.1-pro", "nvidia:minimaxai/minimax-m3.1-flash"):
            registry = nvidia.NvidiaModels(key="fixture-key")
            payload = server.EnqueueRequest(messages=[server.Message(role="user", content="Build a complete Three.js page simulating a car")],
                model=selection, client_id="research-code", use_browser=True, deep_read=True, agent_mode=True)
            job = server.Job("id", "owner", "ip", payload, upstream=registry.route(selection))
            prefix = "```html\n<html><script>const wheelSpeed = speed * ra"
            requests = []
            def service(request):
                body = json.loads(request.content)
                requests.append(body)
                if len(requests) == 1:
                    self.assertIn("Do not invent specifications", body["messages"][-1]["content"])
                    return httpx.Response(200, text="data: " + json.dumps({"choices":[completion({"content":prefix})]}) + "\n\n")
                self.assertEqual(body["messages"][-2]["content"], prefix)
                return stream(completion({"content":"tio;</script></html>\n```"}, "stop"))
            with self.subTest(selection=selection), patch.object(server, "nvidia_models", registry):
                async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as client:
                    await server.stream_answer(job, client, [], True, server.time.monotonic(), agent=True)
                events = [job.events.get_nowait() for _ in range(job.events.qsize())]
                self.assertEqual([event['finish_reason'] for event in events if event.get('phase')=='completion'], ['interrupted','stop'])
                self.assertTrue(any(event.get('issue')=='evidence' for event in events))
                self.assertIn('speed * ratio;</script></html>', ''.join(event['content'] for event in events if event['type']=='token'))
                self.assertEqual(len(registry.minute), 2)

    async def test_every_selectable_chat_can_finish_code_after_an_intro(self):
        registry = nvidia.NvidiaModels(key="fixture-key")
        selected = [row for row in registry.views() if row["ready"] and row["capability"] == "chat"]
        self.assertGreater(len(selected), 1)
        for row in selected:
            registry = nvidia.NvidiaModels(key="fixture-key")
            calls = []
            def service(request):
                payload = json.loads(request.content)
                calls.append(payload)
                self.assertEqual(request.extensions["timeout"]["read"], server.HOSTED_CODE_SEC)
                self.assertNotIn("tools", payload)
                self.assertNotIn("stop", payload)
                self.assertGreaterEqual(payload["max_tokens"], 4096)
                if len(calls) == 1:
                    return stream(completion({"content": "I'll write that page."}, ""),
                                  completion({"tool_calls": [{"index":0,"function":{"name":"unoffered"}}]}, "tool_calls"))
                return stream(completion({"content": "```html\n<!doctype html>\n"}, ""),
                              completion({"content": "<html><body>Complete</body></html>\n```"}, "stop"))
            messages = [server.Message(role="user", content="generate a page using 3JS"),
                        server.Message(role="assistant", content="I'll create it."),server.Message(role="user", content="create")]
            payload = server.EnqueueRequest(messages=messages, model=row["id"], client_id="fixture", use_browser=True)
            job = server.Job("id", "owner", "ip", payload, upstream=registry.route(row["id"]))
            with self.subTest(model=row["id"]), patch.object(server, "nvidia_models", registry):
                self.assertFalse(server.needs_retrieval(payload))
                async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as client:
                    await server.stream_answer(job, client, [], False, server.time.monotonic())
                events = [job.events.get_nowait() for _ in range(job.events.qsize())]
                answer = "".join(e["content"] for e in events if e["type"]=="token")
                self.assertIn("\n<html><body>Complete</body></html>\n", answer)
                self.assertEqual(len(calls), 2)
                self.assertEqual(len(registry.minute), 2)
                self.assertEqual([e["finish_reason"] for e in events if e.get("phase")=="completion"], ["tool_calls","stop"])
                self.assertNotIn("tool", [m["role"] for m in calls[-1]["messages"]])

    async def test_intro_and_length_resume_but_filtered_output_never_replays(self):
        for reason,first,expected in [("stop","Let me build it.",2),("stop","",2),("length","```python\ndef square(n):",2),
                                      ("content_filter","",1)]:
            registry = nvidia.NvidiaModels(key="fixture-key")
            route = registry.route(nvidia.PREFIX+"moonshotai/kimi-k3.1-pro")
            requests = []
            def service(request):
                requests.append(request)
                return stream(completion({"content":first if len(requests)==1 else ("    return n*n\n```" if reason=="length" else "def square(n):\n    return n*n")}, reason if len(requests)==1 else "stop"))
            with self.subTest(reason=reason), patch.object(server,"nvidia_models",registry):
                async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as client:
                    chunks = server.model_completion(client,[{"role":"user","content":"Write square"}],"",upstream=route,
                                                     thought_tokens=0,answer_tokens=4096,temperature=.2,coding=True)
                    if reason=="content_filter":
                        with self.assertRaises(nvidia.NvidiaError):
                            _ = [item async for item in chunks]
                    else:
                        answer = "".join([value async for kind,value in chunks if kind=="content"])
                        self.assertIn("return n*n",answer)
                self.assertEqual(len(requests),expected)

    async def test_continuation_preserves_mid_identifier_and_whitespace(self):
        registry = nvidia.NvidiaModels(key="fixture-key")
        selection = nvidia.PREFIX + "moonshotai/kimi-k3.1-pro"
        prefix = "```python\ndef square(value):\n    return val"
        replies = iter([stream(completion({"content": prefix}, "length")),
                        stream(completion({"content": "ue * value\n```"}, "stop"))])
        with patch.object(server, "nvidia_models", registry):
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: next(replies))) as client:
                tokens = server.model_completion(client, [{"role": "user", "content": "Write square."}], "",
                    upstream=registry.route(selection), thought_tokens=0, answer_tokens=4096, temperature=.2, coding=True)
                answer = "".join([text async for kind, text in tokens if kind == "content"])
                self.assertEqual(answer, prefix + "ue * value\n```")

    async def test_reasoning_only_planner_never_poisons_the_synthesis_route(self):
        registry=nvidia.NvidiaModels(key="fixture-key"); choice=nvidia.PREFIX+"moonshotai/kimi-k3.1-pro"
        def service(request):
            self.assertFalse(json.loads(request.content)["chat_template_kwargs"]["enable_thinking"])
            return stream(completion({"reasoning_content":"fixture"},"length"))
        with patch.object(server,"nvidia_models",registry):
            async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as client:
                with self.assertRaises(ValueError):
                    _=[item async for item in server.model_completion(client,[{"role":"user","content":"Read"}],"",upstream=registry.route(choice),
                        thought_tokens=48,answer_tokens=96,temperature=.2,schema={"type":"object"})]
            self.assertEqual(registry.route(choice).model,"moonshotai/kimi-k3.1-pro")
            self.assertEqual(len(registry.minute),1)

    async def test_transient_http_error_retries_once_and_counts_both_calls(self):
        registry = nvidia.NvidiaModels(key="fixture-key")
        selection = nvidia.PREFIX + "moonshotai/kimi-k3.1-pro"
        replies = iter([httpx.Response(503, headers={"Retry-After": "4"}),
                        stream(completion({"content": "def square(n):\n    return n*n"}, "stop"))])
        with patch.object(server, "nvidia_models", registry), patch.object(server.asyncio, "sleep", new_callable=AsyncMock) as sleep:
            async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: next(replies))) as client:
                chunks = server.model_completion(client, [{"role":"user","content":"Write square."}], "",
                    upstream=registry.route(selection), thought_tokens=0, answer_tokens=4096, temperature=.2, coding=True)
                self.assertIn("return n*n", "".join([text async for kind, text in chunks if kind == "content"]))
            sleep.assert_awaited_once_with(4)
            self.assertEqual(len(registry.minute), 2)

    async def test_planner_503_does_not_disable_final_answer(self):
        registry = nvidia.NvidiaModels(key="fixture-key")
        selection = nvidia.PREFIX + "z-ai/glm-5.3-flash"
        question = [{"role": "user", "content": "Summarize the capacity."}]
        attempts = []

        def service(request):
            attempts.append(request.extensions["timeout"]["read"])
            if len(attempts) == 1:
                return httpx.Response(503)
            return stream(completion({"content": "Four units [Source 1]."}, "stop"))

        with patch.object(server, "nvidia_models", registry):
            async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as client:
                async def collect(timeout, **options):
                    chunks = server.model_completion(client, question, "", upstream=registry.route(selection),
                        thought_tokens=0, answer_tokens=256, temperature=.2, provider_timeout=timeout, **options)
                    return [item async for item in chunks]

                with self.assertRaises(ValueError):
                    await collect(12, schema={"type": "object"})
                self.assertEqual(await collect(100), [("content", "Four units [Source 1].")])
        self.assertEqual(attempts, [12, 100])
        self.assertEqual(len(registry.minute), 2)

    async def test_source_fallback_and_python_activity(self):
        registry=nvidia.NvidiaModels(key="fixture-key"); choice=nvidia.PREFIX+"moonshotai/kimi-k3.1-pro"
        job=server.Job("id","owner","ip",server.EnqueueRequest(messages=[server.Message(role="user",content="Inspect the docs")],
            client_id="qa", model=choice),upstream=registry.route(choice)); run=server.AgentRun(None,python_enabled=True)
        with patch.object(server.python_sandbox,"run",new=AsyncMock(return_value=SimpleNamespace(status="ok",output="4"))):
            await server.agent_tool(job,run,None,server.AgentDecision(action="run_python",args=server.AgentArgs(code="print(2+2)")),"math",1)
        self.assertEqual(run.python_runs,1)
        async def unavailable(*args,**kwargs):
            raise nvidia.NvidiaError(503,"Unavailable")
            yield
        with patch.object(server,"model_completion",unavailable):
            async with httpx.AsyncClient() as client:
                await server.stream_answer(job,client,[{"index":1,"title":"Docs","url":"https://example.org/docs","text":"Capacity is four."}],True,server.time.monotonic(),agent=True)
        events=[job.events.get_nowait() for _ in range(job.events.qsize())]
        self.assertIn("[Source 1]","".join(e["content"] for e in events if e["type"]=="token"))
        self.assertEqual(events[-1]["sources"][0]["url"],"https://example.org/docs")

    async def test_every_hosted_route_synthesizes_visible_cited_content(self):
        registry = nvidia.NvidiaModels(key="fixture-key")
        for row in registry.views():
            if not row["ready"] or row["capability"] != "chat":
                continue
            payload = server.EnqueueRequest(messages=[server.Message(role="user", content="Inspect the CPU budget.")],
                                            client_id="research-fixture", model=row["id"])
            job = server.Job("id", "owner", "ip", payload, upstream=registry.route(row["id"]))
            source = {"index": 1, "url": "https://example.org/budget", "text": "The router has four units.", "title": "Budget"}

            def service(request):
                body = json.loads(request.content)
                self.assertGreaterEqual(body["max_tokens"], 4096)
                self.assertFalse(body.get("chat_template_kwargs", {}).get("enable_thinking"))
                self.assertIn("[Source 1]", body["messages"][-1]["content"])
                return stream(completion({"content": "The router has four units [Source 1]."}, "stop"))

            with self.subTest(model=row["id"]), patch.object(server, "nvidia_models", registry):
                async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as client:
                    await server.stream_answer(job, client, [source], True, server.time.monotonic(), agent=True)
                events = [job.events.get_nowait() for _ in range(job.events.qsize())]
                self.assertEqual("".join(event["content"] for event in events if event["type"] == "token"),
                                 "The router has four units [Source 1].")
                self.assertEqual(events[-1]["sources"][0]["url"], source["url"])
