import asyncio
from contextlib import redirect_stdout
from dataclasses import replace
import io
import json
from pathlib import Path
import tempfile
from types import SimpleNamespace
import unittest
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from starlette.websockets import WebSocketDisconnect
import httpx

from backend import gpu, inference, model_runtime, server
from backend.model_catalog import CATALOG, DEFAULT_MODEL
from backend.presence import Presence, PresenceFrame, STALE_SEC
from kaggle_gpu import kernel, upload_model_dataset

SECRET = "fake-worker-secret-not-used-in-production"
TUNNEL = "https://fixture-kaggle.trycloudflare.com"
ORIGIN = "https://gsor56.github.io"
CONFIG = gpu.KaggleConfig(SECRET, "fixture-token", "owner/openlens-gpu", "owner/qwen3-30b-a3b-gguf", "https://router.example", default_model=gpu.QWEN3)
SESSION = "session-id-fixture-valid-length"


def frame(**changes):
    return {"type": "hello", "session_id": SESSION, "page": "docs", "visible": True,
            "webdriver": False, "interacted": False, **changes}


class WorkerControl(unittest.IsolatedAsyncioTestCase):
    async def test_wake_lock_and_cooldown(self):
        engine = gpu.GPU(CONFIG)
        began = asyncio.Event()

        async def push(config, token):
            began.set()
            await asyncio.Future()

        with patch.object(gpu, "push_kernel", new=AsyncMock(side_effect=push)) as launch:
            self.assertEqual(sum(await asyncio.gather(*(engine.wake() for _ in range(12)))), 1)
            await asyncio.wait_for(began.wait(), 1)
            launch.assert_awaited_once()
            self.assertEqual(engine.status()["state"], "QUEUED_ON_KAGGLE")
            await engine.close()
            engine.waking_since = None
            self.assertFalse(await engine.wake())
            self.assertGreater(engine.status()["retry_after_sec"], 0)

    async def test_presence_requires_continuous_verified_activity(self):
        tracker = Presence(gpu.GPU(CONFIG), lambda: {})
        subscriber = asyncio.Queue(maxsize=1)
        initial = 100.0
        session = tracker.update(PresenceFrame.model_validate(frame()), subscriber, initial)
        self.assertEqual(tracker.tally(initial)[0], 0)
        self.assertIsNone(tracker.humans_since)
        self.assertIsNone(tracker.update(PresenceFrame.model_validate(frame(interacted=True)), asyncio.Queue(), initial + 1))
        tracker.update(PresenceFrame.model_validate(frame(type="heartbeat", interacted=True)), subscriber, initial + 2)
        self.assertEqual(tracker.tally(initial + 2), (1, {"chat": 0, "docs": 1, "live": 0, "home": 0}))
        self.assertEqual(tracker.humans_since, initial + 2)
        tracker.update(PresenceFrame.model_validate(frame(type="heartbeat", interacted=True, visible=False)), subscriber, initial + 3)
        self.assertIsNone(tracker.humans_since)
        tracker.update(PresenceFrame.model_validate(frame(type="heartbeat", interacted=True)), subscriber, initial + 4)
        self.assertEqual(tracker.humans_since, initial + 4)
        tracker.prune(initial + STALE_SEC + 5)
        self.assertNotIn(session.session_id, tracker.sessions)

    async def test_autowake_waits_for_threshold(self):
        tracker = Presence(gpu.GPU(CONFIG), lambda: {})
        tracker.update(PresenceFrame.model_validate(frame(interacted=True)), asyncio.Queue(maxsize=1), gpu.time.monotonic())
        with patch.object(tracker.gpu, "wake", new=AsyncMock()) as wake:
            for elapsed in (0, 6.1):
                tracker.humans_since -= elapsed
                task = asyncio.create_task(tracker.run())
                await asyncio.sleep(0)
                self.assertEqual(wake.await_count, int(elapsed > 0))
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
            wake.assert_awaited_once_with(automatic=True)

    async def test_rejects_wrong_endpoint_model_and_stale_unregistration(self):
        engine = gpu.GPU(CONFIG)
        with patch.object(engine, "healthy", new=AsyncMock(return_value=True)) as healthy:
            for invalid in ("http://127.0.0.1", TUNNEL + "/hidden", TUNNEL + "@127.0.0.1", TUNNEL + ".example.org"):
                self.assertEqual(await engine.register(invalid, gpu.GPU_MODEL, shared=SECRET), ("", 422))
            self.assertEqual(await engine.register(TUNNEL, "wrong-model", shared=SECRET), ("", 422))
            healthy.assert_not_called()
            lease, code = await engine.register(TUNNEL, gpu.GPU_MODEL, shared=SECRET)
            self.assertEqual(code, 200)
            self.assertTrue(engine.route.relay)
            await engine.unregister("wrong-lease-value", shared=SECRET)
            self.assertIsNotNone(engine.route)
            await engine.unregister(lease, shared=SECRET)
            self.assertIsNone(engine.route)

    def test_stages_private_public_only_kernel_and_matches_dataset_pin(self):
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            gpu.stage_kernel(CONFIG, target)
            metadata = json.loads((target / "kernel-metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["machine_shape"], "NvidiaTeslaT4")
            self.assertEqual(metadata["dataset_sources"], [CONFIG.dataset])
            self.assertTrue(metadata["is_private"])
            source = (target / "kernel.py").read_text(encoding="utf-8")
            self.assertIn(CONFIG.router, source)
            for secret in (CONFIG.secret, CONFIG.token):
                self.assertNotIn(secret, source + json.dumps(metadata))
            compile(source, "kernel.py", "exec")
            namespace = {"__name__": "staged_worker"}
            exec(compile(source, "kernel.py", "exec"), namespace)
            self.assertEqual(namespace["SPEC"], kernel.MODELS[gpu.QWEN3])

    def test_qwen4_private_staging_and_launch(self):
        spec = kernel.MODELS[gpu.QWEN4]
        self.assertEqual(upload_model_dataset.staging_path(spec).as_posix(), "/tmp/dataset_stage")
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            config = replace(CONFIG, qwen4_dataset="owner/qwen4-35b-a3b-gguf").for_model(gpu.QWEN4)
            gpu.stage_kernel(config, target)
            self.assertEqual(json.loads((target / "kernel-metadata.json").read_text())["dataset_sources"], [config.qwen4_dataset])
            namespace = {"__name__": "staged_worker"}
            exec(compile((target / "kernel.py").read_text(encoding="utf-8"), "kernel.py", "exec"), namespace)
            self.assertEqual(namespace["SPEC"]["filename"], "Qwen4-35B-A3B-abliterated-Mix-33G.gguf")
            flags = namespace["model_flags"](gpu.QWEN4)
            for flag, expected in (("-c", "16384"), ("--lazy-mode", "off"), ("-ot", "per_layer_token_embd=CPU"),
                                   ("--presence-penalty", "1.0"), ("--spec-type", "none"), ("--flash-attn", "off"),
                                   ("-ctk", "q8_0"), ("-ctv", "f16"), ("--load-mode", "none")):
                self.assertEqual(flags[flags.index(flag)+1], expected)
            for model_id, compat in ((gpu.QWEN3, True), (gpu.QWEN4, False)):
                optional = namespace["model_flags"](model_id, qwen4_t4_compat=compat)
                self.assertEqual(optional[optional.index("--flash-attn") + 1], "auto")
                self.assertEqual(optional[optional.index("-ctv") + 1], "q8_0")
        self.assertEqual(kernel.cuda_release([{"tag_name":"v1.1.1"},{"tag_name":"b99999","assets":[]}]), (kernel.LLAMA,kernel.ARTIFACTS))
        assets = [{"name":name.replace(kernel.LLAMA, "b99999"), "digest":"sha256:"+digest} for name,digest in kernel.ARTIFACTS.items()]
        self.assertEqual(kernel.cuda_release([{"tag_name":"b99999","assets":assets}])[0], "b99999")

    def test_weight_staging_copies_to_scratch_or_prefetches_without_mmap(self):
        with tempfile.TemporaryDirectory() as directory:
            base = Path(directory)
            scratch = base / "scratch"
            scratch.mkdir()
            source = base / "fixture.gguf"
            source.write_bytes(b"GGUFsome weights")
            spec = {"size": source.stat().st_size}
            for free in (36_000_000_000, 34_999_999_999):
                with self.subTest(free=free), patch.object(kernel.shutil, "disk_usage", return_value=SimpleNamespace(free=free)), \
                     patch.object(kernel, "prefetch_weights", wraps=kernel.prefetch_weights) as prefetch, redirect_stdout(io.StringIO()):
                    staged, local = kernel.stage_weights(scratch, source, gpu.QWEN4, spec)
                    if free >= kernel.QWEN4_SCRATCH_MIN:
                        prefetch.assert_not_called()
                        self.assertEqual(staged, scratch / "model.gguf")
                        self.assertEqual(staged.read_bytes(), source.read_bytes())
                        self.assertTrue(local)
                    else:
                        prefetch.assert_called_once_with(source)
                        self.assertEqual(staged, source)
                        self.assertFalse(local)
                    for model_id in (gpu.QWEN4, gpu.QWEN3):
                        flags = kernel.model_flags(model_id, local_weights=local)
                        self.assertEqual(flags[flags.index("--load-mode") + 1], "mmap" if local and model_id == gpu.QWEN3 else "none")
                        self.assertEqual(flags[flags.index("-c") + 1], "16384")

    async def test_raw_cuda_probe_bypasses_template_and_requires_one_token(self):
        for count in (1, 0):
            def handle(request):
                self.assertEqual(str(request.url), kernel.LOCAL + "/completion")
                self.assertEqual(json.loads(request.content), {"prompt": "OK", "n_predict": 1, "temperature": 0, "stream": False})
                return httpx.Response(200, json={"timings": {"predicted_n": count, "predicted_per_second": 17.100}})

            with self.subTest(count=count), redirect_stdout(io.StringIO()) as output:
                async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
                    if count:
                        await kernel.probe_decode(client, {"Authorization": "Bearer " + SECRET})
                        self.assertIn("17.100 tok/s", output.getvalue())
                    else:
                        with self.assertRaisesRegex(RuntimeError, "without generating a token"):
                            await kernel.probe_decode(client, {})

    async def test_local_warmup_caps_output_and_requires_final_text(self):
        for content in ("OK", ""):
            def handle(request):
                self.assertEqual(str(request.url), kernel.LOCAL + "/v1/chat/completions")
                self.assertEqual(request.headers["Authorization"], "Bearer " + SECRET)
                body = json.loads(request.content)
                self.assertEqual(body["messages"], [{"role": "user", "content": "Reply OK"}])
                self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
                self.assertEqual(body["max_tokens"], 8)
                self.assertFalse(body["stream"])
                return httpx.Response(200, json={"choices": [{"message": {"content": content, "reasoning_content": "think"}}],
                                                "timings": {"predicted_per_second": 22.625}})

            with self.subTest(content=content), redirect_stdout(io.StringIO()) as output:
                async with httpx.AsyncClient(transport=httpx.MockTransport(handle)) as client:
                    auth = {"Authorization": "Bearer " + SECRET}
                    if content:
                        await kernel.warm_up(client, auth, gpu.GPU_MODELS[gpu.QWEN4]["name"])
                        self.assertIn("predicted_per_second=22.625 tok/s", output.getvalue())
                    else:
                        with self.assertRaisesRegex(RuntimeError, "no answer"):
                            await kernel.warm_up(client, auth, gpu.GPU_MODELS[gpu.QWEN4]["name"])

    async def test_registration_probes_each_model_with_short_non_thinking_payload(self):
        for model_id in (gpu.QWEN4, gpu.QWEN3):
            name = gpu.GPU_MODELS[model_id]["name"]
            def http_check(request):
                self.assertEqual(request.headers["authorization"], "Bearer " + SECRET)
                body = {"data": [{"id": name}]} if request.url.path.endswith("models") else {"status": "ok"}
                return httpx.Response(200, json=body)

            async def frames(upstream, body, headers):
                self.assertEqual(upstream.model, name)
                self.assertEqual(headers["Authorization"], "Bearer " + SECRET)
                self.assertEqual(body["messages"], [{"role": "user", "content": "Reply with OK."}])
                self.assertEqual(body["max_tokens"], 16)
                self.assertEqual(body["chat_template_kwargs"], {"enable_thinking": False})
                self.assertTrue(body["stream"])
                yield json.dumps({"choices": [{"delta": {"content": "OK"}, "finish_reason": "stop"}]})

            client = httpx.AsyncClient(transport=httpx.MockTransport(http_check))
            with self.subTest(model_id=model_id), patch.object(gpu.httpx, "AsyncClient", return_value=client), \
                 patch.object(inference, "relay_frames", frames):
                _, status = await gpu.GPU(CONFIG).register(TUNNEL, model_id, shared=SECRET)
                self.assertEqual(status, 200)
        self.assertEqual(gpu.VERIFY_INFERENCE_SEC, 60)

    async def test_health_alone_cannot_register_a_worker(self):
        engine = gpu.GPU(CONFIG)
        def http_check(request):
            return httpx.Response(200, json={"data":[{"id":gpu.GPU_MODEL}]} if request.url.path.endswith("models") else {"status":"ok"})
        async def incomplete(*args, **kwargs):
            yield "content", "partial"
            raise RuntimeError("stream lost")
        client = httpx.AsyncClient(transport=httpx.MockTransport(http_check))
        with patch.object(gpu.httpx, "AsyncClient", return_value=client), patch.object(gpu, "upstream_completion", incomplete):
            self.assertEqual(await engine.register(TUNNEL, gpu.GPU_MODEL, shared=SECRET), ("", 503))
        self.assertIsNone(engine.route)

    def test_kernel_idle_requires_no_humans_and_no_active_request(self):
        activity = kernel.Activity()
        self.assertFalse(activity.expired(0, activity.last + 899))
        self.assertFalse(activity.expired(1, activity.last + 901))
        self.assertTrue(activity.expired(0, activity.last + 901))
        activity.inflight = True
        self.assertFalse(activity.expired(0, activity.last + 901))

    def test_private_import_output_stages_and_mounts_without_a_second_download(self):
        configuration = replace(CONFIG, dataset="", model_kernel="owner/openlens-model-import")
        self.assertTrue(configuration.can_wake)
        with tempfile.TemporaryDirectory() as directory:
            target = Path(directory)
            gpu.stage_kernel(configuration, target)
            metadata = json.loads((target / "kernel-metadata.json").read_text(encoding="utf-8"))
            self.assertEqual(metadata["dataset_sources"], [])
            self.assertEqual(metadata["kernel_sources"], [configuration.model_kernel])
            mounted = target / "notebooks" / configuration.model_kernel / "model" / kernel.GGUF
            with patch.object(kernel, "valid_file", side_effect=lambda path: path == mounted):
                self.assertEqual(kernel.model_path(target, configuration.model_kernel, target), mounted)


class RouterIntegration(unittest.TestCase):
    def setUp(self):
        engine = gpu.GPU(CONFIG)
        self.enterContext(patch.object(engine, "healthy", new=AsyncMock(return_value=True)))
        self.enterContext(patch.object(server, "gpu", engine))
        self.enterContext(patch.object(server, "presence", Presence(engine, server.router_view)))
        self.enterContext(patch.object(server, "manager", server.QueueManager()))
        self.enterContext(patch.object(server, "UPSTREAM", None))
        self.enterContext(patch.object(server, "API_SECRET", ""))
        self.enterContext(patch.object(server, "probe_fast", new=AsyncMock(return_value=True)))
        self.client = self.enterContext(TestClient(server.app))

    def test_presence_filters_bots_and_removes_departures(self):
        with self.assertRaises(WebSocketDisconnect), self.client.websocket_connect("/ws/presence", headers={"Origin": "https://example.org"}):
            self.fail("Disallowed origin reached the presence socket")
        with self.client.websocket_connect("/ws/presence", headers={"Origin": ORIGIN}) as channel:
            channel.send_json(frame(webdriver=True, interacted=True))
            self.assertEqual(channel.receive_json(), {"type": "pong"})
            self.assertEqual(channel.receive_json()["active_humans"], 0)
            channel.send_json(frame(type="heartbeat", interacted=True, page="live"))
            for _ in range(6):
                update = channel.receive_json()
                if update.get("active_humans") == 1:
                    break
            self.assertEqual(update["pages"]["live"], 1)
            self.assertNotIn(SESSION, json.dumps(update))
            channel.close()
            while channel.receive()["type"] != "websocket.close":
                pass
        self.assertEqual(self.client.get("/api/live/stats").json()["active_humans"], 0)

    def test_secret_required_and_routes_are_per_message(self):
        data = {"url": TUNNEL, "model": gpu.GPU_MODEL}
        self.assertEqual(self.client.post("/api/gpu/register", json=data).status_code, 403)
        self.assertEqual(self.client.post("/api/gpu/wake", json={}).status_code, 403)
        headers = {"X-GPU-Secret": SECRET}
        registered = self.client.post("/api/gpu/register", json=data, headers=headers)
        self.assertEqual(registered.status_code, 200)
        health = self.client.get("/health").json()
        self.assertEqual((health["model_id"], health["default_model"]), (gpu.QWEN3, gpu.QWEN3))
        self.assertNotIn(TUNNEL, json.dumps(health))
        for model, expected in ((None, gpu.QWEN3), (gpu.QWEN3, gpu.QWEN3), (gpu.QWEN4, "fast"), ("fast", "fast")):
            prompt = {"messages": [{"role": "user", "content": "hi"}], "client_id": expected}
            if model:
                prompt["model"] = model
            ticket = self.client.post("/enqueue", json=prompt)
            self.assertEqual(ticket.json()["model_id"], expected)
            self.client.delete("/jobs/" + ticket.json()["job_id"])
        self.assertEqual(self.client.post("/models/switch", json={"model": "deep"}).status_code, 404)
        self.client.post("/api/gpu/unregister", json={"lease": registered.json()["lease"]}, headers=headers).raise_for_status()
        self.assertEqual(self.client.get("/api/gpu/status").json()["state"], "COOLDOWN")


class RelayIntegration(unittest.IsolatedAsyncioTestCase):
    async def test_only_matching_gpu_is_live_and_qwen4_thinking_uses_its_own_sampling(self):
        engine = gpu.GPU(replace(CONFIG, default_model=gpu.QWEN4))
        self.assertEqual(engine.status()["presets"][gpu.QWEN4]["state"], "pending")
        with patch.object(engine, "healthy", new=AsyncMock(return_value=True)):
            lease, code = await engine.register(TUNNEL, kernel.MODELS[gpu.QWEN4]["name"], shared=SECRET)
            self.assertTrue(lease)
            self.assertEqual(code, 200)
            self.assertEqual((await engine.register(TUNNEL, gpu.GPU_MODEL, shared=SECRET))[1], 409)
        with patch.object(server, "gpu", engine), patch.object(server, "UPSTREAM", None):
            self.assertIs(server.gpu_upstream("gpu"), engine.route)
            self.assertIsNone(server.gpu_upstream(gpu.QWEN3))
            self.assertEqual(engine.status()["active_model_id"], gpu.QWEN4)
        async def relay(upstream, body, headers):
            self.assertEqual((body["temperature"], body["top_p"], body["top_k"], body["presence_penalty"]), (1.0, .95, 20, 1.0))
            yield "[DONE]"
        with patch.object(inference, "relay_frames", relay):
            async with httpx.AsyncClient() as client:
                self.assertEqual([item async for item in inference.upstream_completion(client, engine.route, [], thought_tokens=32, answer_tokens=16, temperature=.2)], [])

    async def test_upstream_sends_schema_and_streams_separate_thoughts(self):
        async def relay(upstream, body, headers):
            self.assertEqual(headers, {"Authorization": "Bearer " + SECRET})
            self.assertTrue(body["chat_template_kwargs"]["enable_thinking"])
            self.assertEqual(body["response_format"]["schema"], {"type": "object"})
            for delta in ({"reasoning_content": "Check it."}, {"content": "{}"}):
                yield json.dumps({"choices": [{"delta": delta}]})
            yield "[DONE]"

        route = inference.Upstream(TUNNEL + "/v1", gpu.GPU_MODEL, SECRET, relay=True)
        with patch.object(inference, "relay_frames", relay):
            async with httpx.AsyncClient() as client:
                events = [event async for event in inference.upstream_completion(client, route,
                          [{"role": "user", "content": "Calculate."}], thought_tokens=48, answer_tokens=96,
                          temperature=.2, schema={"type": "object"})]
        self.assertEqual(events, [("thinking", "Check it."), ("content", "{}")])

    async def test_mid_prefill_gpu_failure_reuses_job_on_cpu(self):
        engine = gpu.GPU(CONFIG)
        route = inference.Upstream(TUNNEL + "/v1", gpu.GPU_MODEL, SECRET, relay=True)
        engine.registered = gpu.Registration(route, "lease")
        payload = server.EnqueueRequest(messages=[server.Message(role="user", content="hi")], client_id="qa", use_browser=False)
        job = server.Job("ticket", "owner", "address", payload, upstream=route)

        async def chunks(*args, upstream=None, **kwargs):
            if upstream:
                raise httpx.RequestError("GPU down")
            yield "content", "CPU reply"

        fit = AsyncMock(return_value=([{"role": "user", "content": "hi"}], [], "prompt"))
        with patch.object(server, "gpu", engine), patch.object(server, "fit_context", fit), patch.object(server, "model_completion", chunks):
            async with httpx.AsyncClient() as client:
                await server.stream_answer(job, client, [], False, gpu.time.monotonic())
        self.assertEqual([call.kwargs["upstream"] for call in fit.await_args_list], [route, None])
        events = [job.events.get_nowait() for _ in range(job.events.qsize())]
        self.assertIn({"type": "token", "content": "CPU reply"}, events)
        self.assertIsNone(engine.route)


class LocalModelTests(unittest.TestCase):
    def test_fast_is_the_only_local_weight_and_preserves_cpu_flags(self):
        self.assertEqual(set(CATALOG), {"fast"})
        with tempfile.TemporaryDirectory() as folder, patch.object(model_runtime, "installed", return_value=True), \
             patch.object(model_runtime.subprocess, "Popen") as process:
            runtime = model_runtime.ModelRuntime("http://llama", managed=True, root=Path(folder))
            self.assertEqual(runtime.model, DEFAULT_MODEL)
            runtime.spawn(DEFAULT_MODEL)
            command = process.call_args.args[0]
            for flag, value in {"--load-mode": "none", "--parallel": "1", "-c": "4096", "--poll": "0"}.items():
                self.assertEqual(command[command.index(flag) + 1], value)
            self.assertIn("--cache-prompt", command)

    def test_thinking_tags_split_across_chunks_do_not_leak(self):
        parser = inference.TaggedThought()
        parts = list(parser.feed("<thi"))
        parts += parser.feed("nk>Verify the page.</th")
        parts += parser.feed("ink>Final ans")
        parts += parser.feed("wer. <", final=True)
        self.assertEqual(parts, [("thinking", "Verify the page."), ("content", "Final ans"), ("content", "wer. <")])

    def test_no_think_prefix_follows_clean_user_content(self):
        user = "<|im_start|>user\nhi<|im_end|>\n"
        self.assertEqual(inference.assistant_prefix(user) + inference.THINK_OPEN + inference.THINK_CLOSE,
                         user + "<|im_start|>assistant\n<think>\n\n</think>\n\n")
        self.assertEqual(inference.sampling(0, 0.2)["temperature"], 0.2)
        self.assertEqual(inference.sampling(224, 0.2)["temperature"], 0.6)
