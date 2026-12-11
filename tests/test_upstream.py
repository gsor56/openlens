import asyncio
import json
import os
import unittest
from contextlib import aclosing
from unittest.mock import AsyncMock, patch

import httpx

from backend import inference, research, server
from backend.model_runtime import ModelRuntime


def frame(delta, finish=None):
    return f"data: {json.dumps({'choices': [{'delta': delta, 'finish_reason': finish}]})}\n\n"


class UpstreamIntegration(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.decisions = []
        self.reject_json_mode = False
        self.upstream = inference.Upstream("https://inference.example/v1", "gpu-model", "upstream-key")
        real_client = httpx.AsyncClient

        def provider(request):
            self.assertEqual(str(request.url), "https://inference.example/v1/chat/completions")
            self.assertEqual(request.headers["Authorization"], "Bearer upstream-key")
            body = json.loads(request.content)
            self.calls.append(body)
            self.assertEqual(body["model"], "gpu-model")
            self.assertTrue(body["stream"])
            latest = body["messages"][-1]["content"]
            if "Return exactly one JSON object" in latest:
                if body.get("response_format") and self.reject_json_mode:
                    return httpx.Response(400)
                delta = {"content": json.dumps(self.decisions.pop(0))}
            elif "<evidence>" in latest:
                self.assertIn("Verified facts about the project", latest)
                delta = {"content": "FastAPI listens on port 8000 [Source 1]."}
            else:
                delta = {"content": "<think>Private draft</think>Hello from the GPU fixture."}
            text = frame({"reasoning_content": "Checking the source."}) + frame(delta) + frame({}, "stop")
            return httpx.Response(200, text=text, headers={"Content-Type": "text/event-stream"})

        self.client = await self.enterAsyncContext(real_client(transport=httpx.ASGITransport(app=server.app), base_url="http://test"))
        transport = httpx.MockTransport(provider)
        self.enterContext(patch.object(server.httpx, "AsyncClient", lambda **kwargs: real_client(transport=transport, **kwargs)))
        self.enterContext(patch.object(server, "UPSTREAM", self.upstream))
        self.enterContext(patch.object(server, "model_runtime", ModelRuntime("http://unused-llama")))
        self.enterContext(patch.object(server, "manager", server.QueueManager()))
        self.enterContext(patch.object(server, "API_SECRET", ""))
        await self.enterAsyncContext(server.lifespan(server.app))

    async def collect(self, question, *, agent=False):
        response = await self.client.post("/enqueue", json={"messages": [{"role": "user", "content": question}],
            "client_id": "test", "use_browser": agent, "deep_read": agent, "agent_mode": agent})
        self.assertEqual(response.status_code, 200)
        stream = await asyncio.wait_for(self.client.get("/stream/" + response.json()["job_id"]), 3)
        events = [json.loads(line[6:]) for line in stream.text.splitlines() if line.startswith("data: ")]
        self.assertEqual(events[-1]["type"], "done")
        return events

    async def test_chat_uses_upstream_without_tokenizer_or_local_health_probe(self):
        state = (await self.client.get("/health")).json()
        self.assertEqual((state["model_id"], state["model"], state["model_provider"]), ("upstream", "gpu-model", "upstream"))
        self.assertEqual(state["default_model"], "qwen4-35b-a3b")
        self.assertEqual({model["id"] for model in state["models"] if model.get("provider") != "third-party"}, {"qwen4-35b-a3b", "qwen3-30b-a3b", "fast"})
        self.assertEqual(self.calls, [])
        events = await self.collect("hi")
        self.assertEqual("".join(event["content"] for event in events if event["type"] == "token"), "Hello from the GPU fixture.")
        self.assertFalse(any(event["type"] == "thinking" for event in events))
        self.assertEqual(len(self.calls), 1)
        self.assertEqual(self.calls[0]["messages"][-1], {"role": "user", "content": "hi"})

    async def test_research_continues_when_provider_only_accepts_plain_chat_json(self):
        self.reject_json_mode = True
        self.decisions = [{"action": "browse_url", "args": {"target": "T1"}}, {"action": "final", "args": {}}]
        url = "https://example.org/architecture"
        page = research.Page(url, "Project architecture", "Verified facts about the project: FastAPI listens on port 8000.", [])
        with patch.object(research, "browse_page", new=AsyncMock(return_value=page)) as read:
            events = await self.collect(f"Inspect {url} and describe the topology.", agent=True)
        read.assert_awaited_once()
        self.assertTrue(any(event["type"] == "thinking" for event in events))
        self.assertIn("[Source 1]", "".join(event["content"] for event in events if event["type"] == "token"))
        self.assertEqual([source["url"] for event in events if event["type"] == "sources" for source in event["sources"]], [url])
        self.assertGreaterEqual(len(self.calls), 3)
        self.assertIn("response_format", self.calls[0])
        self.assertNotIn("response_format", self.calls[1])


class UpstreamTransport(unittest.IsolatedAsyncioTestCase):
    def test_upstream_env_is_optional_and_rejects_insecure_remote_urls(self):
        with patch.dict(os.environ, {"UPSTREAM_BASE_URL": "", "UPSTREAM_API_KEY": "", "UPSTREAM_MODEL": ""}):
            self.assertIsNone(inference.Upstream.from_env())
        with patch.dict(os.environ, {"UPSTREAM_BASE_URL": "http://inference.example/v1", "UPSTREAM_MODEL": "test"}):
            with self.assertRaisesRegex(ValueError, "HTTPS"):
                inference.Upstream.from_env()

    async def test_cancel_closes_upstream_stream_at_the_current_delta(self):
        received, closed = asyncio.Event(), asyncio.Event()

        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield frame({"content": "First answer delta"}).encode()
                await asyncio.Future()

            async def aclose(self):
                closed.set()

        upstream = inference.Upstream("https://inference.example/v1", "fixture")
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda _: httpx.Response(200, stream=Stream()))) as client:
            async def stream():
                async with aclosing(inference.upstream_completion(client, upstream, [{"role": "user", "content": "hi"}],
                        thought_tokens=0, answer_tokens=20, temperature=0.2)) as chunks:
                    async for delta in chunks:
                        self.assertEqual(delta, ("content", "First answer delta"))
                        received.set()

            task = asyncio.create_task(stream())
            await asyncio.wait_for(received.wait(), timeout=2)
            task.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await task
            self.assertTrue(closed.is_set())
