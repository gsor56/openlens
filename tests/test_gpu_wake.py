import asyncio
from contextlib import redirect_stdout
from dataclasses import replace
from io import StringIO
import json
import os
from pathlib import Path
from threading import Barrier
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from backend import gpu, server
from backend.gpu_wake import BOOT_DEADLINE, WAKE_COOLDOWN, WAKE_TOKEN_TTL, WakeLedger
from kaggle_gpu import kernel


CONFIG = gpu.KaggleConfig(token="fixture-account-token", kernel="owner/openlens-gpu", router="https://router.example",
    qwen3_dataset="owner/qwen3-30b-a3b-gguf", qwen4_dataset="owner/qwen4-35b-a3b-gguf")
TUNNEL = "https://wake-fixture.trycloudflare.com"
WORKER_KEY = "ephemeral-inference-key-for-wake-testing"


class WakeLaunch(unittest.IsolatedAsyncioTestCase):
    async def test_loopback_metrics_accepts_name_or_origin_but_not_other_urls(self):
        for value, origin in [(TUNNEL[8:], TUNNEL), (TUNNEL, TUNNEL), (TUNNEL + "/path", None),
                              ("http://localhost", None), (None, None)]:
            with self.subTest(value=value):
                def metrics(request):
                    self.assertEqual(str(request.url), "http://127.0.0.1:49312/quicktunnel")
                    return httpx.Response(200, json={"hostname": value})
                client = httpx.AsyncClient(transport=httpx.MockTransport(metrics))
                with patch.object(gpu.httpx, "AsyncClient", return_value=client):
                    if origin:
                        self.assertEqual(await gpu.quick_tunnel_origin(), origin)
                    else:
                        with self.assertRaises(gpu.WakePushError):
                            await gpu.quick_tunnel_origin()

    async def test_exit_zero_does_not_mask_kernel_rejection(self):
        gpu.check_push_result(0, b"Kernel version 7 successfully pushed. Please check progress at Kaggle.")
        for code, output, reason in [(0, b"Kernel push error: fixture-credential", "did not confirm"),
                                     (0, b"not valid dataset sources\nKernel version 7 successfully pushed.", "private datasets"),
                                     (1, b"403 Client Error: Forbidden", "account access"),
                                     (1, b"Kernel push error: weekly quota", "quota")]:
            with self.subTest(code=code, reason=reason), self.assertRaisesRegex(gpu.WakePushError, reason) as error:
                gpu.check_push_result(code, output)
            self.assertNotIn("fixture-credential", str(error.exception))


class WakeCredentials(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.now = 1_800_000_000
        self.enterContext(patch.object(gpu, "wall_time", side_effect=lambda: self.now))

    async def issue(self, engine, model=gpu.QWEN3):
        with patch.object(gpu, "push_kernel", new_callable=AsyncMock) as push:
            self.assertTrue(await engine.wake(model_id=model))
            await engine.push_task
            config, token = push.await_args.args
        self.assertEqual(config.model_id, model)
        self.assertRegex(token, r"^[\w-]{43}$")
        self.assertNotIn(token, json.dumps(engine.status()))
        return token

    async def test_model_binding_atomic_replay_and_keyed_shutdown(self):
        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine)
        with patch.object(engine, "healthy", new_callable=AsyncMock, return_value=True) as probe:
            for model, supplied, key, expected in [(gpu.QWEN4, token, WORKER_KEY, 403), (gpu.QWEN3, "wrong", WORKER_KEY, 403),
                    (gpu.QWEN3, None, WORKER_KEY, 403), (gpu.QWEN3, token, None, 422), (gpu.QWEN3, token, token, 422)]:
                self.assertEqual((await engine.register(TUNNEL, model, wake_token=supplied, worker_key=key))[1], expected)
            probe.assert_not_awaited()
            async def register():
                return await engine.register(TUNNEL, gpu.QWEN3, wake_token=token, worker_key=WORKER_KEY)
            results = await asyncio.gather(register(), register())
            self.assertEqual(sorted(status for _, status in results), [200, 403])
            lease = next(value for value, status in results if status == 200)
            probe.assert_awaited_once_with(engine.route, verify_stream=True)
            self.assertEqual(engine.route.api_key, WORKER_KEY)
            self.assertFalse(await engine.unregister(lease, bearer=token))
            self.assertFalse(await engine.unregister("old-lease", bearer=WORKER_KEY))
            self.assertTrue(await engine.unregister(lease, bearer=WORKER_KEY))
            self.assertEqual(await register(), ("", 403))
        self.assertNotIn(WORKER_KEY, json.dumps(engine.status()))

    async def test_early_boot_claim_is_single_use_model_bound_and_expires(self):
        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine, gpu.QWEN4)
        other_key = "fixture-wrong-ephemeral-inference-key"
        self.assertEqual(await engine.claim(gpu.QWEN3, token, WORKER_KEY), "model_mismatch")
        self.assertEqual(await engine.claim(gpu.QWEN4, token, token), "invalid_worker_key")
        self.now += WAKE_TOKEN_TTL - 1
        self.assertEqual(await engine.claim(gpu.QWEN4, token, WORKER_KEY), "")
        self.assertEqual(await engine.claim(gpu.QWEN4, token, other_key), "token_replayed")
        self.assertEqual(engine.wakes.state(self.now).boot_until, self.now + BOOT_DEADLINE)
        self.assertNotIn(WORKER_KEY, json.dumps(engine.status()))
        self.now += 1
        with patch.object(engine, "healthy", new=AsyncMock(return_value=True)) as probe:
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, wake_token=token, worker_key=WORKER_KEY))[1], 403)
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN3, bearer=WORKER_KEY, worker_key=WORKER_KEY))[1], 403)
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, bearer=other_key, worker_key=WORKER_KEY))[1], 403)
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, bearer=WORKER_KEY, worker_key=other_key))[1], 403)
            probe.assert_not_awaited()
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, bearer=WORKER_KEY, worker_key=WORKER_KEY))[1], 200)
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, bearer=WORKER_KEY, worker_key=WORKER_KEY))[1], 403)

        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine, gpu.QWEN4)
        issued_at = self.now
        self.assertEqual(await engine.claim(gpu.QWEN4, token, WORKER_KEY), "")
        with patch.object(engine, "healthy", new_callable=AsyncMock) as probe:
            def expire(*_args, **_kwargs):
                self.now = issued_at + BOOT_DEADLINE
                return True
            probe.side_effect = expire
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, bearer=WORKER_KEY, worker_key=WORKER_KEY))[1], 403)
            self.assertIsNone(engine.route)

    async def test_expiry_before_and_during_probe(self):
        for during in (False, True):
            engine = gpu.GPU(CONFIG)
            token = await self.issue(engine)
            expires_at = self.now + WAKE_TOKEN_TTL
            if not during:
                self.now = expires_at
                self.assertEqual(await engine.claim(gpu.QWEN3, token, WORKER_KEY), "token_expired")
            async def probe(*args, **kwargs):
                self.now = expires_at
                return True
            with patch.object(engine, "healthy", new=AsyncMock(side_effect=probe)) as verify:
                self.assertEqual(await engine.register(TUNNEL, gpu.QWEN3, wake_token=token, worker_key=WORKER_KEY), ("", 403))
                self.assertEqual(verify.await_count, int(during))
            self.assertIsNone(engine.route)

    async def test_unconfirmed_push_keeps_grant_and_unhealthy_worker_can_retry(self):
        engine = gpu.GPU(CONFIG)
        with patch.object(gpu, "push_kernel", new=AsyncMock(side_effect=RuntimeError)) as push:
            await engine.wake(model_id=gpu.QWEN4)
            await engine.push_task
            old = push.await_args.args[1]
        self.assertEqual(engine.status()["state"], "QUEUED_ON_KAGGLE")
        self.assertFalse(await engine.wake(model_id=gpu.QWEN4))
        self.now += 720
        engine.fail(engine.fsm.tick(self.now))
        self.assertEqual(engine.status()["state"], "COOLDOWN")
        self.now += 60
        token = await self.issue(engine, gpu.QWEN4)
        self.assertNotEqual(old, token)
        with patch.object(engine, "healthy", new=AsyncMock(side_effect=[False, True])) as verify:
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, wake_token=old, worker_key=WORKER_KEY))[1], 403)
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, wake_token=token, worker_key=WORKER_KEY))[1], 503)
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, wake_token=token, worker_key=WORKER_KEY))[1], 200)
            self.assertEqual(verify.await_count, 2)

    async def test_restart_during_queue_and_boot_preserves_grant_and_cooldown(self):
        with tempfile.TemporaryDirectory() as temporary:
            ledger = Path(temporary) / "secrets" / "wakes.sqlite3"
            engine = gpu.GPU(CONFIG, ledger_path=ledger)
            token = await self.issue(engine)
            await engine.close()
            self.now += 900
            restarted = gpu.GPU(CONFIG, ledger_path=ledger)
            self.assertEqual(restarted.status()["model_id"], gpu.QWEN3)
            self.assertFalse(await restarted.wake(model_id=gpu.QWEN4))
            self.assertEqual(await restarted.claim(gpu.QWEN3, token, WORKER_KEY), "")
            await restarted.close()
            self.now += 301
            restarted = gpu.GPU(CONFIG, ledger_path=ledger)
            self.assertTrue(restarted.status()["boot_claimed"])
            self.assertEqual(await restarted.claim(gpu.QWEN3, token, WORKER_KEY), "token_replayed")
            self.assertFalse(await restarted.wake(model_id=gpu.QWEN4))
            with patch.object(restarted, "healthy", new=AsyncMock(return_value=True)):
                lease, status = await restarted.register(TUNNEL, gpu.QWEN3, bearer=WORKER_KEY, worker_key=WORKER_KEY)
            self.assertEqual(status, 200)
            restarted = gpu.GPU(CONFIG, ledger_path=ledger)
            self.assertFalse(await restarted.wake(model_id=gpu.QWEN4))
            self.assertTrue(await restarted.unregister(lease, bearer=WORKER_KEY))
            self.assertFalse(await restarted.wake(model_id=gpu.QWEN4))
            self.now += WAKE_COOLDOWN
            await self.issue(restarted, gpu.QWEN4)
            for secret in (token, WORKER_KEY, lease):
                self.assertNotIn(secret.encode(), ledger.read_bytes())
            if os.name == "posix":
                self.assertEqual(ledger.stat().st_mode & 0o777, 0o600)

    async def test_multiple_connections_admit_and_claim_only_once(self):
        with tempfile.TemporaryDirectory() as temporary:
            ledger = Path(temporary) / "wakes.sqlite3"
            launchers = [WakeLedger(ledger), WakeLedger(ledger)]
            tokens = ["first-valid-wake-token-for-concurrency", "second-valid-wake-token-for-concurrency"]
            barrier = Barrier(2)

            def issue(connection, token):
                barrier.wait(timeout=2)
                return connection.issue(token, gpu.QWEN3, self.now)

            results = await asyncio.gather(*(asyncio.to_thread(issue, connection, token)
                                             for connection, token in zip(launchers, tokens, strict=True)))
            self.assertEqual(sorted(results), [False, True])
            token = tokens[results.index(True)]

            def claim(connection):
                barrier.wait(timeout=2)
                return connection.claim(gpu.QWEN3, token, WORKER_KEY, self.now)

            reasons = await asyncio.gather(*(asyncio.to_thread(claim, connection) for connection in launchers))
            self.assertEqual(sorted(reasons), ["", "token_replayed"])

    async def test_storage_failure_never_pushes(self):
        with tempfile.TemporaryDirectory() as temporary:
            parent = Path(temporary) / "file"
            parent.touch()
            engine = gpu.GPU(CONFIG, ledger_path=parent / "wakes.sqlite3")
            with patch.object(gpu, "push_kernel", new_callable=AsyncMock) as push:
                self.assertFalse(await engine.wake())
                self.assertFalse(engine.status()["wake_available"])
                push.assert_not_called()

    async def test_private_stage_and_no_kaggle_secrets_in_wake_mode(self):
        for model in gpu.GPU_MODELS:
            engine = gpu.GPU(CONFIG)
            token = await self.issue(engine, model)
            with tempfile.TemporaryDirectory() as temporary:
                target = Path(temporary)
                gpu.stage_kernel(CONFIG.for_model(model), target, token)
                metadata = json.loads((target / "kernel-metadata.json").read_text())
                self.assertIs(metadata["is_private"], True)
                self.assertEqual(set(metadata["dataset_sources"]), {CONFIG.qwen3_dataset, CONFIG.qwen4_dataset})
                source = (target / "kernel.py").read_text(encoding="utf-8")
                self.assertNotIn(CONFIG.token, source)
                namespace = {"__name__": "staged"}
                stray = {"GPU_MODEL_ID": "wrong-model", "ALTARE_PUBLIC_URL": "https://stale.example", "WAKE_TOKEN": "wrong-token"}
                with patch.dict(os.environ, stray, clear=True), patch.dict("sys.modules", {"kaggle_secrets": None}):
                    exec(compile(source, "kernel.py", "exec"), namespace)
                    self.assertEqual(namespace["deployment_setting"]("ALTARE_PUBLIC_URL"), CONFIG.router)
                    self.assertEqual(namespace["registration_headers"](), {"X-Wake-Token": token})
                    self.assertNotIn("WAKE_TOKEN", namespace["DEPLOYMENT"])
                self.assertEqual(namespace["MODEL_ID"], model)


class WorkerDiagnostics(unittest.TestCase):
    def test_router_and_cloudflare_rejections_have_safe_correlatable_logs(self):
        outputs = StringIO()
        with redirect_stdout(outputs):
            kernel.log_router_response("Boot claim", httpx.Response(403, headers={"Server": "cloudflare",
                "X-OpenLens-GPU-Router": "wake-v2", "X-OpenLens-GPU-Request-Id": "test-id", "Set-Cookie": "secret-cookie"},
                json={"detail": "Invalid or expired wake credential.", "echo": WORKER_KEY}), WORKER_KEY)
            kernel.log_router_response("Boot claim", httpx.Response(403, headers={"CF-Mitigated": "challenge", "CF-Ray": "test-ray"},
                text="Blocked " + "x" * 3000))
        logs = outputs.getvalue()
        for expected in ("OpenLens router", "test-id", "Invalid or expired wake credential.", "[redacted]", "Cloudflare mitigation", "test-ray", "[truncated]"):
            self.assertIn(expected, logs)
        for unexpected in (WORKER_KEY, "secret-cookie"):
            self.assertNotIn(unexpected, logs)


class WakeEndpoints(unittest.TestCase):
    def test_operator_pause_reloads_without_a_restart_and_keeps_operator_wake(self):
        with tempfile.TemporaryDirectory() as temporary:
            gate = Path(temporary) / "operator-only"
            gate.write_text("1")
            engine = gpu.GPU(replace(CONFIG, secret=WORKER_KEY), operator_only_path=gate)
            with patch.object(server, "gpu", engine), patch.object(server.presence, "gpu", engine), \
                 patch.object(server, "API_SECRET", ""), patch.object(server.presence, "verified", return_value=True), \
                 patch.object(gpu, "push_kernel", new_callable=AsyncMock) as push, TestClient(server.app) as client:
                self.assertFalse(client.get("/api/gpu/status").json()["automatic_wake"])
                self.assertFalse(client.get("/api/gpu/status").json()["wake_available"])
                self.assertFalse(client.portal.call(lambda: engine.wake(automatic=True)))
                self.assertEqual(client.post("/api/gpu/wake", json={"session_id": "fixture-session-id-0001"}).status_code, 403)
                push.assert_not_called()
                gate.write_text("0")
                self.assertTrue(client.get("/api/gpu/status").json()["automatic_wake"])
                gate.write_text("1")
                result = client.post("/api/gpu/wake", json={"model": gpu.QWEN3}, headers={"X-GPU-Secret": WORKER_KEY})
                self.assertEqual(result.status_code, 200)
                self.assertTrue(result.json()["started"])
                client.portal.call(asyncio.sleep, 0)
                push.assert_awaited_once()

    def test_boot_claim_keeps_waking_until_verified_registration(self):
        engine = gpu.GPU(CONFIG)
        with patch.object(server, "gpu", engine), patch.object(server.presence, "gpu", engine), \
             patch.object(gpu, "push_kernel", new_callable=AsyncMock) as push, \
             patch.object(engine, "healthy", new=AsyncMock(return_value=True)) as probe, TestClient(server.app) as client:
            self.assertTrue(client.portal.call(engine.wake))
            client.portal.call(asyncio.sleep, 0)
            token = push.await_args.args[1]
            claim = {"model": gpu.QWEN4, "worker_api_key": WORKER_KEY}
            auth = {"X-Wake-Token": token}
            accepted = client.post("/api/gpu/claim", json=claim, headers={**auth, "Origin": "https://other.example"})
            self.assertEqual(accepted.status_code, 204)
            self.assertNotIn("access-control-allow-origin", accepted.headers)
            self.assertEqual(accepted.headers["X-OpenLens-GPU-Router"], "wake-v2")
            with self.assertLogs("uvicorn.error", level="WARNING") as logs:
                rejected = client.post("/api/gpu/claim", json=claim, headers=auth)
            self.assertEqual(rejected.status_code, 403)
            self.assertEqual(rejected.headers["X-OpenLens-GPU-Router"], "wake-v2")
            self.assertIn("reason=token_replayed", logs.output[0])
            self.assertIn(rejected.headers["X-OpenLens-GPU-Request-Id"], logs.output[0])
            self.assertNotIn(token, logs.output[0])
            status = client.get("/api/gpu/status").json()
            self.assertEqual(status["state"], "WARMING_UP")
            self.assertTrue(status["boot_claimed"])
            probe.assert_not_awaited()
            registered = client.post("/api/gpu/register", json={**claim, "url": TUNNEL},
                                     headers={"Authorization": "Bearer " + WORKER_KEY})
            self.assertEqual(registered.status_code, 200)
            self.assertEqual(client.get("/api/gpu/status").json()["active_model_id"], gpu.QWEN4)

    def test_registration_and_unregister_over_http(self):
        engine = gpu.GPU(CONFIG)
        with patch.object(server, "gpu", engine), patch.object(server.presence, "gpu", engine), \
             patch.object(gpu, "push_kernel", new_callable=AsyncMock) as push, \
             patch.object(engine, "healthy", new=AsyncMock(return_value=True)), TestClient(server.app) as client:
            self.assertTrue(client.portal.call(engine.wake))
            client.portal.call(asyncio.sleep, 0)
            token = push.await_args.args[1]
            data = {"url": TUNNEL, "model": gpu.QWEN4, "worker_api_key": WORKER_KEY}
            auth = {"X-Wake-Token": token}
            registered = client.post("/api/gpu/register", json=data, headers=auth)
            self.assertEqual(registered.status_code, 200)
            self.assertEqual(client.post("/api/gpu/register", json=data, headers=auth).status_code, 403)
            self.assertEqual(client.get("/api/gpu/status").json()["active_model_id"], gpu.QWEN4)
            lease = {"lease": registered.json()["lease"]}
            self.assertEqual(client.post("/api/gpu/unregister", json=lease, headers=auth).status_code, 403)
            self.assertEqual(client.post("/api/gpu/unregister", json=lease, headers={"Authorization": "Bearer " + WORKER_KEY}).status_code, 200)
            self.assertIsNone(engine.route)
