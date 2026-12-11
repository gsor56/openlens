import asyncio
import base64
from contextlib import suppress
import json
from pathlib import Path
import unittest
from unittest.mock import patch

import httpx

from backend import images, nvidia, server


KEY = "nvapi-fixture-not-a-real-secret"
FIRST_IMAGE = "black-forest-labs/flux.2-klein-4b"
SECOND_IMAGE = "black-forest-labs/flux-3-image-klein"
PNG = base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+a8MEAAAAASUVORK5CYII=")


def image_catalog():
    catalog = nvidia.load_catalog()
    for row in catalog["models"]:
        if row["id"] in {FIRST_IMAGE, SECOND_IMAGE}:
            row["status"] = "working"
    return catalog


def payload(client, *, model="fast", auto=True, question="Hi", tools=False):
    return server.EnqueueRequest(client_id=client, messages=[server.Message(role="user", content=question)],
                                 model=model, auto_route=auto, use_browser=tools, deep_read=tools, agent_mode=tools)


class PressureTests(unittest.IsolatedAsyncioTestCase):
    async def timed_wait(self, predicate):
        async with asyncio.timeout(2):
            while not predicate():
                await asyncio.sleep(.005)

    async def exercise(self, queue, jobs):
        try:
            for job in jobs:
                queue.remove(job)
            await asyncio.gather(*(job.task for job in jobs if job.task), return_exceptions=True)
        finally:
            queue.worker_task.cancel()
            with suppress(asyncio.CancelledError):
                await queue.worker_task

    async def test_burst_reroutes_only_opted_in_requests_and_releases_cancelled_slot(self):
        queue = server.QueueManager()
        jobs = [server.Job(str(index), str(index), "fixture", payload(str(index), auto=index != 1)) for index in range(10)]
        running = []

        async def hold(job, _):
            running.append(job.id)
            await asyncio.Event().wait()

        with patch.object(server, "generate", hold), patch.object(server, "job_lock", asyncio.Semaphore(1)), \
             patch.object(server, "nvidia_models", nvidia.NvidiaModels(key=KEY)), \
             patch.object(server, "HOSTED_SLOTS", 3), patch.object(server, "AUTO_LOAD_THRESHOLD", 3):
            queue.worker_task = asyncio.create_task(queue.worker())
            try:
                for job in jobs:
                    queue.jobs[job.id] = job
                    queue.pending.append(job.id)
                    queue.ready.set()
                    if job is jobs[0]:
                        await self.timed_wait(lambda: job.id in running)
                        self.assertEqual(job.slot, "fast")
                        self.assertFalse(job.auto_routed)
                    if job is jobs[1]:
                        self.assertFalse(queue.claim(job))
                await self.timed_wait(lambda: len(running) == 4)
                self.assertEqual(running, ["0", "2", "3", "4"])
                self.assertEqual(len({job.slot for job in queue.active.values()}), 4)
                self.assertTrue(all(jobs[index].auto_routed for index in (2, 3, 4)))
                queue.remove(jobs[0])
                await self.timed_wait(lambda: "1" in running)
                self.assertEqual(jobs[1].slot, "fast")
                self.assertFalse(jobs[1].auto_routed)
            finally:
                await self.exercise(queue, jobs)

    async def test_images_do_not_steal_a_chat_route_and_research_stays_serial(self):
        queue = server.QueueManager()
        models = nvidia.NvidiaModels(key=KEY, catalog=image_catalog())
        first = models.route(nvidia.PREFIX + FIRST_IMAGE, capability="image")
        second = models.route(nvidia.PREFIX + SECOND_IMAGE, capability="image")
        busy = server.Job("one", "a", "fixture", payload("a"), upstream=first, image=True, slot=server.route_id(first))
        image_job = server.Job("two", "b", "fixture", payload("b"), upstream=first, image=True)
        tools = server.Job("three", "c", "fixture", payload("c", question="Research this site", tools=True), slot="fast")
        queued_tools = server.Job("four", "d", "fixture", payload("d", question="Research this site", tools=True))
        queue.active = {busy.id: busy, tools.id: tools}
        queue.pending.extend((image_job.id, queued_tools.id))
        with patch.object(server, "nvidia_models", models), patch.object(server, "HOSTED_SLOTS", 3):
            self.assertTrue(queue.claim(image_job))
            self.assertEqual(image_job.upstream, second)
            self.assertFalse(queue.claim(queued_tools))


class ImageTests(unittest.IsolatedAsyncioTestCase):
    async def test_generation_accepts_only_an_actual_bounded_success_artifact(self):
        models = nvidia.NvidiaModels(key=KEY, catalog=image_catalog())
        route = models.route(nvidia.PREFIX + SECOND_IMAGE, capability="image")

        def mock(request):
            self.assertEqual(request.url.path, "/v1/genai/" + SECOND_IMAGE)
            self.assertEqual(request.headers["Authorization"], "Bearer " + KEY)
            self.assertNotIn(b"/image", request.content)
            return httpx.Response(200, json={"artifacts": [{"base64": base64.b64encode(PNG).decode(), "finishReason": "SUCCESS"}]})

        async with httpx.AsyncClient(transport=httpx.MockTransport(mock)) as client:
            self.assertEqual(await images.generate(client, route, "/image a blue prism"), images.Image(PNG, "image/png"))
        with self.assertRaises(images.ImageError):
            images.decode_image(b'{"artifacts":[{"finishReason":"CONTENT_FILTERED"}]}')
        with self.assertRaises(images.ImageError):
            images.decode_image(b'{"artifacts":[{"finishReason":"SUCCESS","base64":"eHh4"}]}')

    async def test_maker_image_uses_only_fixed_origin_and_never_sends_credentials(self):
        models = nvidia.NvidiaModels(key="")
        route = models.route(nvidia.PREFIX + FIRST_IMAGE, capability="image")
        ticket = "a" * 32
        file = images.MAKER_ORIGIN + "/gradio_api/file=/tmp/gradio/" + "b" * 64 + "/image.webp"
        webp = (Path(__file__).parent / "fixtures" / "maker-single-frame.webp").read_bytes()
        returned = [file]
        fetched = []

        def service(request):
            self.assertNotIn("Authorization", request.headers)
            fetched.append(str(request.url))
            if str(request.url) == images.MAKER_CALL:
                self.assertEqual(json.loads(request.content)["data"][0], "a yellow boat")
                return httpx.Response(200, json={"event_id": ticket})
            if str(request.url) == images.MAKER_CALL + "/" + ticket:
                body = "event: heartbeat\r\ndata: null\r\n\r\nevent: complete\r\ndata: " + json.dumps([{"url": returned[0]}]) + "\r\n\r\n"
                return httpx.Response(200, text=body, headers={"content-type": "text/event-stream"})
            self.assertEqual(str(request.url), file)
            return httpx.Response(200, content=webp, headers={"content-type":"image/webp"})

        async with httpx.AsyncClient(transport=httpx.MockTransport(service)) as client:
            answer = await images.generate(client, route, "/image a yellow boat")
            self.assertEqual((answer.data, answer.extension), (webp, "webp"))
            for invalid in ("https://other.invalid/result.webp", images.MAKER_ORIGIN + "/gradio_api/file=/etc/passwd"):
                returned[0] = invalid
                with self.assertRaises(images.ImageError):
                    await images.generate(client, route, "/image a yellow boat")
                self.assertNotIn(invalid, fetched)

    async def test_maker_and_chat_budgets_are_independent(self):
        now = [100.0]
        models = nvidia.NvidiaModels(key=KEY, clock=lambda: now[0])
        models.rejected("nvidia/nemotron-3.5-bolt-e4b", 429, "180")
        await models.admit(FIRST_IMAGE, capability="image")
        self.assertEqual(len(models.image_day), 1)
        self.assertFalse(models.day)
        now[0] += 30
        await models.admit(FIRST_IMAGE, capability="image")
        self.assertEqual(models.retry_at, 280.0)
        models.maker_enabled = False
        with self.assertRaises(nvidia.NvidiaError):
            models.route(nvidia.PREFIX + FIRST_IMAGE, capability="image")

    async def test_intent_and_explicit_image_preference_with_ephemeral_download(self):
        queue = server.QueueManager()
        models = nvidia.NvidiaModels(key=KEY, catalog=image_catalog())
        now = [0.0]
        store = images.ImageStore(clock=lambda: now[0])
        with patch.object(server, "manager", queue), patch.object(server, "nvidia_models", models), \
             patch.object(server, "artifacts", store), patch.object(server, "API_SECRET", ""):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                cases = ((payload("a", question="Generate an image of a sunrise", tools=True), nvidia.PREFIX + FIRST_IMAGE, "image"),
                         (payload("b", model=nvidia.PREFIX + SECOND_IMAGE, question="A purple prism"), nvidia.PREFIX + SECOND_IMAGE, "image"),
                         (payload("c", question="How do I generate an image in Python?"), "fast", "chat"),
                         (payload("d", question="Generate a Docker image"), "fast", "chat"))
                for request, model, capability in cases:
                    response = await client.post("/enqueue", json=request.model_dump())
                    result = response.raise_for_status().json()
                    self.assertEqual((result["model_id"], result["capability"]), (model, capability))
                    self.assertFalse(result["agent_mode"])
                path = "/artifacts/" + store.put(images.Image(PNG, "image/png"))
                result = await client.get(path)
                self.assertEqual(result.content, PNG)
                self.assertEqual(result.headers["cache-control"], "no-store")
                now[0] = images.ARTIFACT_TTL
                self.assertEqual((await client.get(path)).status_code, 404)
