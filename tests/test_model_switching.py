import asyncio
import os
from pathlib import Path
import tempfile
import unittest
from unittest.mock import Mock, patch

import httpx

from backend import inference, model_catalog, model_runtime, server
from backend.model_catalog import CATALOG, DEFAULT_MODEL
from backend.model_runtime import ModelRuntime


class ModelSwitching(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.runtime = ModelRuntime("http://llama", managed=True)
        self.runtime.process = Mock(poll=Mock(return_value=None))
        self.runtime.serving = True
        self.calls = []
        self.release = asyncio.Event()
        self.fail = False

        async def stop():
            self.calls.append("stop")
            self.runtime.process = None
            self.runtime.serving = False

        async def load(model):
            self.assertIsNone(self.runtime.process)
            self.calls.append(model.key)
            self.runtime.process = Mock(poll=Mock(return_value=None))
            await self.release.wait()
            if model.key == "smart" and self.fail:
                raise RuntimeError("could not load")
            self.runtime.model = model
            self.runtime.serving = True

        self.enterContext(patch.object(self.runtime, "stop", stop))
        self.enterContext(patch.object(self.runtime, "load", load))
        self.enterContext(patch.object(server, "model_runtime", self.runtime))
        self.enterContext(patch.object(server, "manager", server.QueueManager()))
        self.enterContext(patch.object(server, "installed", return_value=True))
        self.enterContext(patch.object(model_catalog, "installed", return_value=True))
        self.enterContext(patch.object(server, "API_SECRET", ""))
        self.enterContext(patch.object(server, "ENABLE_DEEP_MODEL", True))
        self.enterContext(patch.object(server, "MODEL_SWITCH_KEY", "owner"))
        self.admin_headers = {"X-OpenLens-Model-Key": "owner"}
        self.client = await self.enterAsyncContext(httpx.AsyncClient(
            transport=httpx.ASGITransport(app=server.app), base_url="http://test"))
        self.addAsyncCleanup(self.runtime.close)

    async def test_switch_waits_for_idle_and_blocks_enqueue_until_ready(self):
        server.manager.pending.append("job")
        self.assertEqual((await self.client.post("/models/switch", json={"model": "smart"}, headers=self.admin_headers)).status_code, 409)
        server.manager.pending.clear()
        response = await self.client.post("/models/switch", json={"model": "deep"}, headers=self.admin_headers)
        self.assertEqual(response.status_code, 202)
        state = (await self.client.get("/health")).json()
        self.assertFalse(state["model_ready"])
        self.assertEqual((state["model_id"], state["model_loading"]), ("fast", "smart"))
        payload = {"messages": [{"role": "user", "content": "hi"}], "client_id": "test"}
        self.assertEqual((await self.client.post("/enqueue", json=payload)).status_code, 503)
        self.assertEqual((await self.client.post("/models/switch", json={"model": "fast"}, headers=self.admin_headers)).status_code, 409)
        self.release.set()
        await self.runtime.transition
        state = (await self.client.get("/health")).json()
        self.assertEqual(state["model"], CATALOG["smart"].name)
        self.assertTrue(state["model_ready"])
        self.assertEqual(self.calls, ["stop", "smart"])
        queued = await self.client.post("/enqueue", json=payload)
        self.assertEqual(server.manager.jobs[queued.json()["job_id"]].model, CATALOG["smart"])

    async def test_switch_failure_restores_the_previous_model(self):
        self.fail = True
        self.release.set()
        self.assertEqual((await self.client.post("/models/switch", json={"model": "smart"}, headers=self.admin_headers)).status_code, 202)
        await self.runtime.transition
        self.assertEqual(self.calls, ["stop", "smart", "stop", "fast"])
        state = (await self.client.get("/health")).json()
        self.assertEqual(state["model"], DEFAULT_MODEL.name)
        self.assertTrue(state["model_ready"])
        self.assertIn("previous model", state["model_error"])

    async def test_optional_gate_and_fixed_catalog(self):
        with patch.object(server, "MODEL_SWITCH_KEY", "owner"):
            denied = await self.client.post("/models/switch", json={"model": "fast"})
            self.assertEqual(denied.status_code, 403)
            headers = {"X-OpenLens-Model-Key": "owner"}
            denied = await self.client.post("/models/switch", json={"model": "other.gguf"}, headers=headers)
            self.assertEqual(denied.status_code, 422)
            okay = await self.client.post("/models/switch", json={"model": "fast"}, headers=headers)
            self.assertEqual(okay.status_code, 200)
            self.assertEqual(self.calls, [])

    async def test_deep_requires_both_enable_flag_and_correct_key(self):
        for alias in ("smart", "deep"):
            denied = await self.client.post("/models/switch", json={"model": alias})
            self.assertEqual(denied.status_code, 403)
        denied = await self.client.post("/models/switch", json={"model": "deep"}, headers={"X-OpenLens-Model-Key": "wrong"})
        self.assertEqual(denied.status_code, 403)
        for name, value in (("ENABLE_DEEP_MODEL", False), ("MODEL_SWITCH_KEY", "")):
            with patch.object(server, name, value):
                denied = await self.client.post("/models/switch", json={"model": "deep"}, headers=self.admin_headers)
                self.assertEqual(denied.status_code, 403)
                state = (await self.client.get("/health")).json()
                models = {model["id"]: model for model in state["models"]}
                self.assertTrue(models["fast"]["enabled"])
                self.assertTrue(models["smart"]["installed"])
                self.assertTrue(models["smart"]["admin_only"])
                self.assertFalse(models["smart"]["enabled"])
        self.assertEqual(self.calls, [])

    def test_fast_boot_ignores_legacy_profile_env(self):
        with patch.dict(os.environ, {"OPENLENS_MODEL_PROFILE": "smart"}):
            self.assertEqual(ModelRuntime("http://llama", managed=True).model, DEFAULT_MODEL)


class ThinkingDeltas(unittest.TestCase):
    def test_tags_split_across_chunks_do_not_leak_into_the_answer(self):
        parser = inference.TaggedThought()
        parts = list(parser.feed("<thi"))
        parts += parser.feed("nk>Verify the page.</th")
        parts += parser.feed("ink>Final ans")
        parts += parser.feed("wer. <", final=True)
        self.assertEqual(parts, [("thinking", "Verify the page."), ("content", "Final ans"), ("content", "wer. <")])

    def test_no_think_prefix_follows_the_clean_user_content(self):
        user = "<|im_start|>user\nhi<|im_end|>\n"
        prompt = inference.assistant_prefix(user) + inference.THINK_OPEN + inference.THINK_CLOSE
        self.assertEqual(prompt, user + "<|im_start|>assistant\n<think>\n\n</think>\n\n")
        self.assertEqual(inference.sampling(0, 0.2)["temperature"], 0.2)
        self.assertEqual(inference.sampling(224, 0.2)["temperature"], 0.6)


class ModelProcessFlags(unittest.TestCase):
    def test_deep_loads_without_buffering_the_weights_as_page_cache(self):
        with tempfile.TemporaryDirectory() as folder, patch.object(model_runtime, "installed", return_value=True), \
             patch.object(model_runtime.subprocess, "Popen") as process:
            runtime = ModelRuntime("http://llama", managed=True, root=Path(folder))
            for profile, mode in (("fast", "none"), ("smart", "dio")):
                runtime.spawn(CATALOG[profile])
                command = process.call_args.args[0]
                self.assertEqual(command[command.index("--load-mode") + 1], mode)
                self.assertEqual(command[command.index("--parallel") + 1], "1")
