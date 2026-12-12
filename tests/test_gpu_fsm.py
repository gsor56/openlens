import asyncio
import json
from pathlib import Path
import tempfile
import time
import unittest
from unittest.mock import AsyncMock, patch
import httpx

from fastapi.testclient import TestClient
from backend import gpu, server, telemetry
from backend import inference
from backend.gpu_fsm import GPUState, STATES
from tests.test_gpu_wake import CONFIG, WORKER_KEY, TUNNEL


class StateTests(unittest.TestCase):
    def test_queue_timeout_terminal_status_and_cooldown(self):
        state = GPUState()
        state.transition("QUEUED_ON_KAGGLE", model_id=gpu.QWEN4, now=100)
        self.assertEqual(state.reconcile("QUEUED", now=819), "")
        self.assertEqual(state.tick(820), "")
        self.assertEqual(state.state, "QUEUED_ON_KAGGLE")
        self.assertTrue(state.data["manual_stop_hold"])
        self.assertEqual(state.data["queued_since"], 100)
        self.assertIn("timed out", state.data["reason"])
        state.transition("COOLDOWN", now=820)
        state.tick(879)
        self.assertEqual(state.state, "COOLDOWN")
        state.tick(880)
        self.assertEqual(state.state, "SLEEPING")
        for status in ("ERROR", "CANCEL_ACKNOWLEDGED", "COMPLETE"):
            state.transition("BOOTING", now=100)
            self.assertIn(status, state.reconcile(status, now=101))

    def test_claim_phase_live_heartbeat_and_persistence(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / "gpu_state.json"
            state = GPUState(path)
            state.transition("QUEUED_ON_KAGGLE", model_id=gpu.QWEN3, now=100)
            state.reconcile("RUNNING", now=110)
            self.assertEqual(state.state, "BOOTING")
            state.transition("WARMING_UP", now=111)
            state.reconcile("RUNNING", now=112)
            self.assertEqual(state.state, "WARMING_UP")
            state.transition("LIVE", now=200)
            self.assertEqual(state.tick(289), "")
            self.assertIn("3 heartbeats", state.tick(290))
            self.assertEqual(GPUState(path).state, "LIVE")
            self.assertEqual(len(STATES), 6)

    def test_exact_native_and_estimated_metrics(self):
        metrics = telemetry.Metrics(started=100)
        metrics.chunk("", now=100.5)
        self.assertIsNone(metrics.first)
        metrics.chunk("hello", now=101.6)
        metrics.chunk(" world", now=102.6)
        self.assertEqual(metrics.snapshot("fast", "fast_cpu", now=103)["ttft_ms"], 1600)
        self.assertTrue(metrics.snapshot("fast", "fast_cpu", final=True, now=103)["tokens_estimated"])
        metrics.usage({"usage": {"completion_tokens": 20}})
        summary = metrics.snapshot("hosted", "hosted_api", final=True, now=103)
        self.assertEqual(summary["completion_tokens"], 20)
        self.assertEqual(summary["tok_per_sec"], 20)
        metrics.usage({"timings": {"predicted_n": 8, "predicted_per_second": 21.795}})
        self.assertEqual(metrics.snapshot("gpu", "kaggle_gpu", final=True, now=103)["tok_per_sec"], 21.8)
        with tempfile.TemporaryDirectory() as directory:
            store = telemetry.Summary(Path(directory) / "metrics_summary.json")
            for _ in range(55):
                store.record(summary)
            self.assertEqual(store.snapshot()["hosted"]["completions"], 50)
            self.assertEqual(telemetry.Summary(store.path).snapshot(), store.snapshot())


class LifecycleTests(unittest.IsolatedAsyncioTestCase):
    async def test_live_stop_shuts_down_worker_and_aborts_heartbeat(self):
        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine)
        await engine.claim(gpu.QWEN4, token, WORKER_KEY)
        with patch.object(engine, "healthy", new=AsyncMock(return_value=True)):
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, worker_key=WORKER_KEY, bearer=WORKER_KEY))[1], 200)
        route = engine.route
        with patch.object(engine, "shutdown", new_callable=AsyncMock) as shutdown:
            await engine.stop_worker()
            if engine.shutdown_tasks:
                await asyncio.gather(*engine.shutdown_tasks)
            shutdown.assert_awaited_once_with(route)
        self.assertIsNone(engine.route)
        self.assertTrue(engine.fsm.data["manual_stop_hold"])
        self.assertEqual(await engine.heartbeat(WORKER_KEY, {}), {"stop": True})

    async def test_definite_batch_limit_rejection_releases_wake_immediately(self):
        engine = gpu.GPU(CONFIG)
        def rejected(*args):
            gpu.check_push_result(0, b"Kernel push error: Maximum batch GPU session count of 2 reached.")
        with patch.object(gpu, "push_kernel", new=AsyncMock(side_effect=rejected)):
            self.assertTrue(await engine.wake())
            await engine.push_task
        self.assertEqual(engine.fsm.state, "COOLDOWN")
        self.assertIsNone(engine.wakes.state(time.time()).model_id)
        self.assertIn("session count of 2", engine.failure)
        self.assertTrue(engine.fsm.data["manual_stop_hold"])
        engine.fsm.tick(time.time() + 61)
        self.assertFalse(await engine.wake(automatic=True))

    async def test_preflight_queued_running_and_unknown_never_push(self):
        for status in ("QUEUED", "RUNNING", "UNKNOWN"):
            engine = gpu.GPU(CONFIG)
            with patch.object(gpu, "read_kaggle_status", new=AsyncMock(return_value=status)), \
                 patch.object(gpu.asyncio, "create_subprocess_exec", new_callable=AsyncMock) as launch:
                self.assertTrue(await engine.wake())
                await engine.push_task
                launch.assert_not_awaited()
            expected = {"QUEUED": "QUEUED_ON_KAGGLE", "RUNNING": "BOOTING", "UNKNOWN": "COOLDOWN"}[status]
            self.assertEqual(engine.fsm.state, expected)
            self.assertIsNone(engine.wakes.state(time.time()).model_id)
            if status == "UNKNOWN":
                self.assertTrue(engine.fsm.data["manual_stop_hold"])

    async def test_queued_timeout_keeps_model_lock_and_elapsed_time(self):
        engine = gpu.GPU(CONFIG)
        engine.fsm.transition("QUEUED_ON_KAGGLE", model_id=gpu.QWEN3, now=time.time() - 800)
        self.assertEqual(engine.fsm.tick(), "")
        self.assertFalse(await engine.wake(model_id=gpu.QWEN4))
        status = engine.status()
        self.assertEqual(status["state"], "QUEUED_ON_KAGGLE")
        self.assertEqual(status["model_id"], gpu.QWEN3)
        self.assertGreaterEqual(status["queued_elapsed_sec"], 800)
        self.assertIn("elapsed", status["phase_label"])

    async def test_stop_cancels_pending_submission(self):
        engine = gpu.GPU(CONFIG)
        began = asyncio.Event()
        async def pending(*args):
            began.set()
            await asyncio.Event().wait()
        with patch.object(gpu, "push_kernel", new=pending):
            self.assertTrue(await engine.wake())
            await began.wait()
            await asyncio.wait_for(engine.stop_worker(), 1)
        self.assertTrue(engine.push_task.cancelled())
        self.assertEqual(engine.fsm.state, "SLEEPING")
        self.assertTrue(engine.fsm.data["manual_stop_hold"])

    async def test_terminal_preflight_allows_exactly_one_push(self):
        process = AsyncMock()
        process.returncode = 0
        process.stdout.read.side_effect = [b"Kernel version 28 successfully pushed.", b""]
        process.wait.return_value = 0
        with patch.object(gpu, "read_kaggle_status", new=AsyncMock(return_value="COMPLETE")) as status, \
             patch.object(gpu.shutil, "which", return_value="kaggle"), \
             patch.object(gpu.asyncio, "create_subprocess_exec", new=AsyncMock(return_value=process)) as launch:
            await gpu.push_kernel(CONFIG.for_model(gpu.QWEN4), "a" * 43)
        status.assert_awaited_once()
        launch.assert_awaited_once()
        self.assertEqual(launch.await_args.args[1:3], ("kernels", "push"))

    async def test_status_failure_pauses_without_submission(self):
        engine = gpu.GPU(CONFIG)
        with patch.object(gpu, "read_kaggle_status", new=AsyncMock(side_effect=TimeoutError)), \
             patch.object(gpu.asyncio, "create_subprocess_exec", new_callable=AsyncMock) as launch:
            self.assertTrue(await engine.wake())
            await engine.push_task
        launch.assert_not_awaited()
        self.assertTrue(engine.fsm.data["manual_stop_hold"])
        self.assertEqual(engine.status()["phase_label"], "Paused · cooling down")

    async def test_server_text_does_not_inflate_model_speed_windows(self):
        metrics = telemetry.Metrics(started=100)
        metrics.chunk("Source excerpt", now=102)
        result = metrics.snapshot("hosted", "hosted_api", final=True, now=102)
        self.assertEqual(result["model_id"], "server_response")
        self.assertEqual(result["tok_per_sec"], 0)
        with tempfile.TemporaryDirectory() as directory:
            store = telemetry.Summary(Path(directory) / "metrics_summary.json")
            store.record(result)
            self.assertEqual(store.snapshot(), {})

    async def test_openai_usage_after_finish_is_exact_not_double_counted(self):
        frames = [{"choices": [{"delta": {"content": "hello"}, "finish_reason": None}]},
                  {"choices": [{"delta": {}, "finish_reason": "stop"}], "usage": {"completion_tokens": 2}},
                  {"choices": [], "usage": {"completion_tokens": 2}}]
        def respond(request):
            self.assertTrue(json.loads(request.content)["stream_options"]["include_usage"])
            return httpx.Response(200, text="".join("data: " + json.dumps(frame) + "\n\n" for frame in frames) + "data: [DONE]\n\n")
        meter = telemetry.Metrics()
        context_token = telemetry.current.set(meter)
        try:
            async with httpx.AsyncClient(transport=httpx.MockTransport(respond)) as client:
                route = inference.Upstream("https://fixture.example/v1", "fixture", service="nvidia")
                chunks = [chunk async for chunk in inference.upstream_completion(client, route, [{"role": "user", "content": "hi"}],
                           thought_tokens=0, answer_tokens=16, temperature=0.2)]
                self.assertEqual(chunks, [("content", "hello")])
                self.assertEqual(meter.exact_tokens, 2)
        finally:
            telemetry.current.reset(context_token)

    async def test_stop_during_registration_does_not_wait_for_probe(self):
        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine)
        began = asyncio.Event()
        release = asyncio.Event()
        async def probe(*args, **kwargs):
            began.set()
            await release.wait()
            return True
        with patch.object(engine, "healthy", new=probe):
            registering = asyncio.create_task(engine.register(TUNNEL, gpu.QWEN4, wake_token=token, worker_key=WORKER_KEY))
            await began.wait()
            await asyncio.wait_for(engine.stop_worker(), 0.5)
            release.set()
            self.assertEqual((await registering)[1], 403)
        self.assertEqual(engine.fsm.state, "SLEEPING")

    async def test_live_updates_and_final_summary_are_ordered(self):
        payload = server.EnqueueRequest(messages=[server.Message(role="user", content="hi")], client_id="metrics-fixture", model="fast", use_browser=False)
        job = server.Job("fixture-job", "owner", "ip", payload)
        async def generate(*args):
            await server.emit(job, "thinking", content="reason")
            await asyncio.sleep(0.6)
            await server.emit(job, "token", content="answer")
            telemetry.current.get().usage({"timings": {"predicted_n": 12, "predicted_per_second": 24.5}})
        with tempfile.TemporaryDirectory() as directory, patch.object(server, "generate", new=generate), patch.object(server, "metrics_summary", telemetry.Summary(Path(directory) / "summary.json")):
            await server.QueueManager().run_job(job)
            events = []
            while not job.events.empty():
                events.append(job.events.get_nowait())
            metrics = [event for event in events if event["type"] == "metrics"]
            self.assertFalse(metrics[0]["final"])
            self.assertTrue(metrics[-1]["final"])
            self.assertEqual(metrics[-1]["completion_tokens"], 12)
            self.assertEqual(metrics[-1]["tok_per_sec"], 24.5)
            self.assertEqual(events[-2]["type"], "metrics")
            self.assertEqual(events[-1]["type"], "done")

    async def issue(self, engine):
        with patch.object(gpu, "push_kernel", new_callable=AsyncMock) as push:
            self.assertTrue(await engine.wake(model_id=gpu.QWEN4))
            await engine.push_task
            return push.await_args.args[1]

    async def test_stop_abort_manual_hold_start_and_model_lock(self):
        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine)
        for state in ("QUEUED_ON_KAGGLE", "BOOTING", "WARMING_UP", "LIVE"):
            engine.fsm.transition(state)
            self.assertFalse(await engine.wake(model_id=gpu.QWEN3))
        await engine.stop_worker()
        self.assertEqual(engine.fsm.state, "SLEEPING")
        self.assertTrue(engine.fsm.data["manual_stop_hold"])
        self.assertFalse(await engine.wake(automatic=True))
        self.assertEqual(engine.wakes.credential(token, "", time.time()), "aborted")
        await self.issue(engine)
        self.assertFalse(engine.fsm.data["manual_stop_hold"])

    async def test_heartbeat_missed_failover_and_failed_callback(self):
        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine)
        self.assertEqual(await engine.claim(gpu.QWEN4, token, WORKER_KEY), "")
        with patch.object(engine, "healthy", new_callable=AsyncMock, return_value=True):
            lease, status = await engine.register(TUNNEL, gpu.QWEN4, worker_key=WORKER_KEY, bearer=WORKER_KEY)
        self.assertEqual(status, 200)
        self.assertIsNotNone(engine.route)
        self.assertEqual(await engine.heartbeat(WORKER_KEY, {}), {"stop": False})
        engine.fsm.data["last_heartbeat"] = time.time() - 90
        engine.fail(engine.fsm.tick())
        self.assertIsNone(engine.route)
        self.assertEqual(engine.fsm.state, "COOLDOWN")
        self.assertEqual(await engine.heartbeat(WORKER_KEY, {}), {"stop": True})
        second = gpu.GPU(CONFIG)
        token = await self.issue(second)
        with patch.object(server, "gpu", second), patch.object(server.presence, "gpu", second):
            with TestClient(server.app) as client:
                began = time.monotonic()
                response = client.post("/api/gpu/failed", json={"reason": "CUDA failed", "tail_logs": "fixture"}, headers={"X-Wake-Token": token})
                self.assertEqual(response.status_code, 200)
                self.assertLess(time.monotonic() - began, 1)
                self.assertEqual(second.fsm.state, "COOLDOWN")
                self.assertIsNone(second.wakes.state(time.time()).model_id)
                self.assertEqual(client.post("/api/gpu/failed", json={"reason": "bad"}).status_code, 403)
