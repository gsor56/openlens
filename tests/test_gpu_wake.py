import asyncio
import json
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import AsyncMock, patch

import httpx
from fastapi.testclient import TestClient

from backend import gpu, server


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
    async def issue(self, engine, model=gpu.QWEN3):
        with patch.object(gpu, "push_kernel", new_callable=AsyncMock) as push:
            self.assertTrue(await engine.wake(model_id=model))
            await engine.push_task
            config, token = push.await_args.args
        self.assertEqual(config.model_id, model)
        self.assertRegex(token, r"^[\w-]{43}$")
        self.assertNotIn(token, repr(engine.grant) + json.dumps(engine.status()))
        return token

    async def test_model_binding_atomic_replay_and_keyed_shutdown(self):
        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine)
        self.assertEqual(engine.grant.expires_at, engine.waking_since + 600)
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
            self.assertTrue(engine.grant.used)
            self.assertFalse(await engine.unregister(lease, bearer=token))
            self.assertFalse(await engine.unregister("old-lease", bearer=WORKER_KEY))
            self.assertTrue(await engine.unregister(lease, bearer=WORKER_KEY))
            self.assertEqual(await register(), ("", 403))
        self.assertNotIn(WORKER_KEY, json.dumps(engine.status()))

    async def test_early_boot_claim_is_single_use_model_bound_and_expires(self):
        engine = gpu.GPU(CONFIG)
        token = await self.issue(engine, gpu.QWEN4)
        other_key = "fixture-wrong-ephemeral-inference-key"
        self.assertFalse(await engine.claim(gpu.QWEN3, token, WORKER_KEY))
        self.assertFalse(await engine.claim(gpu.QWEN4, token, token))
        self.assertTrue(await engine.claim(gpu.QWEN4, token, WORKER_KEY))
        self.assertFalse(await engine.claim(gpu.QWEN4, token, other_key))
        self.assertEqual(engine.grant.deadline, engine.waking_since + gpu.BOOT_DEADLINE)
        self.assertNotIn(WORKER_KEY, repr(engine.grant) + json.dumps(engine.status()))
        engine.grant.expires_at = gpu.time.monotonic() - 1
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
        expiry = engine.grant.expires_at
        engine.grant.expires_at = gpu.time.monotonic() - 1
        self.assertFalse(await engine.claim(gpu.QWEN4, token, WORKER_KEY))
        engine.grant.expires_at = expiry
        self.assertTrue(await engine.claim(gpu.QWEN4, token, WORKER_KEY))
        with patch.object(engine, "healthy", new_callable=AsyncMock) as probe:
            def expire(*_args, **_kwargs):
                engine.grant.claimed = engine.grant.claimed[0], gpu.time.monotonic() - 1
                return True
            probe.side_effect = expire
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, bearer=WORKER_KEY, worker_key=WORKER_KEY))[1], 403)
            self.assertIsNone(engine.route)

    async def test_expiry_before_and_during_probe(self):
        for during in (False, True):
            engine = gpu.GPU(CONFIG)
            token = await self.issue(engine)
            if not during:
                engine.grant.expires_at = gpu.time.monotonic()
            async def probe(*args, **kwargs):
                engine.grant.expires_at = gpu.time.monotonic()
                return True
            with patch.object(engine, "healthy", new=AsyncMock(side_effect=probe)) as verify:
                self.assertEqual(await engine.register(TUNNEL, gpu.QWEN3, wake_token=token, worker_key=WORKER_KEY), ("", 403))
                self.assertEqual(verify.await_count, int(during))
            self.assertIsNone(engine.route)

    async def test_push_failure_revokes_and_next_push_rotates(self):
        engine = gpu.GPU(CONFIG)
        with patch.object(gpu, "push_kernel", new=AsyncMock(side_effect=RuntimeError)) as push:
            await engine.wake(model_id=gpu.QWEN4)
            await engine.push_task
            old = push.await_args.args[1]
        self.assertIsNone(engine.grant)
        self.assertFalse(await engine.wake(model_id=gpu.QWEN4))
        engine.next_push = 0
        token = await self.issue(engine, gpu.QWEN4)
        self.assertNotEqual(old, token)
        with patch.object(engine, "healthy", new=AsyncMock(side_effect=[False, True])) as verify:
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, wake_token=old, worker_key=WORKER_KEY))[1], 403)
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, wake_token=token, worker_key=WORKER_KEY))[1], 503)
            self.assertFalse(engine.grant.used)
            self.assertEqual((await engine.register(TUNNEL, gpu.QWEN4, wake_token=token, worker_key=WORKER_KEY))[1], 200)
            self.assertEqual(verify.await_count, 2)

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
                exec(compile(source, "kernel.py", "exec"), namespace)
                with patch.dict(os.environ, clear=True), patch.dict("sys.modules", {"kaggle_secrets": None}):
                    self.assertEqual(namespace["registration_headers"](), {"X-Wake-Token": token})
                    self.assertNotIn("WAKE_TOKEN", namespace["DEPLOYMENT"])
                self.assertEqual(namespace["MODEL_ID"], model)


class WakeEndpoints(unittest.TestCase):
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
            self.assertEqual(client.post("/api/gpu/claim", json=claim, headers=auth).status_code, 204)
            self.assertEqual(client.post("/api/gpu/claim", json=claim, headers=auth).status_code, 403)
            self.assertEqual(client.get("/api/gpu/status").json()["state"], "waking")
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
