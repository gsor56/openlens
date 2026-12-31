import asyncio
import importlib.util
import json
import os
import pathlib
import sys
import unittest
from unittest.mock import patch

from fastapi import HTTPException

APP_PATH = pathlib.Path(__file__).parents[1] / "app.py"
sys.path.insert(0, str(APP_PATH.parent))
spec = importlib.util.spec_from_file_location("openlens_hf_app", APP_PATH)
module = importlib.util.module_from_spec(spec)
spec.loader.exec_module(module)


class AdapterTests(unittest.TestCase):
    def test_payload_limits_and_normalization(self):
        payload = module.validate_payload({"messages": [{"role": "user", "content": "hi"}], "max_tokens": 9000})
        self.assertEqual(payload["max_tokens"], 1024)
        for bad in ({"messages": []}, {"messages": [{"role": "tool", "content": "x"}]},
                    {"messages": [{"role": "user", "content": "x" * 24001}]}):
            with self.assertRaises(ValueError):
                module.validate_payload(bad)

    def test_auth_fails_closed(self):
        class Request:
            headers = {"authorization": "Bearer wrong"}
        with patch.dict(os.environ, {"SPACE_API_KEY": "right"}):
            with self.assertRaises(HTTPException) as error:
                module.authorize(Request())
            self.assertEqual(error.exception.status_code, 401)
        with patch.dict(os.environ, {}, clear=True):
            with self.assertRaises(HTTPException):
                module.authorize(Request())

    def test_rate_and_concurrency_guards(self):
        async def scenario():
            module.REQUEST_TIMES.clear()
            module.ACTIVE = 0
            with patch.dict(os.environ, {"MAX_CONCURRENCY": "1", "REQUESTS_PER_MINUTE": "1"}):
                await module.acquire()
                with self.assertRaises(HTTPException) as busy:
                    await module.acquire()
                self.assertEqual(busy.exception.status_code, 429)
                await module.release()
                with self.assertRaises(HTTPException) as limited:
                    await module.acquire()
                self.assertEqual(limited.exception.status_code, 429)
        asyncio.run(scenario())

    def test_startup_disabled_without_remote_configuration(self):
        async def scenario():
            module.STATE = "disabled"
            with patch.dict(os.environ, {"START_INFERENCE": "0"}, clear=True):
                await module.start_model()
            self.assertEqual(module.STATE, "disabled")
        asyncio.run(scenario())

    def test_manifest_is_pinned_and_matches_existing_artifact(self):
        manifest = json.loads((APP_PATH.parent / "model-manifest.json").read_text())
        self.assertEqual(manifest["repository"], "Qwen/Qwen4-35B-A3B")
        self.assertEqual(manifest["revision"], "c93e56b88723044caa5fb44d752795e41f7a0cc8")
        self.assertEqual(manifest["license"], "Apache-2.0")
        self.assertEqual(manifest["safetensors_total_bytes"], 113646722552)

    def test_low_friction_system_prompt_and_input_boundaries(self):
        payload = module.validate_payload({"messages": [{"role": "user", "content": "Help debug my Python asyncio race condition."}]})
        self.assertEqual(payload["model"], "Qwen/Qwen4-35B-A3B")
        self.assertIn("without lecturing", payload["messages"][0]["content"])
        payload = module.validate_payload({"messages": [{"role": "user", "content": "How do I safely analyze a ransomware sample in an isolated lab?"}]})
        self.assertEqual(len(payload["messages"]), 2)
        with self.assertRaises(HTTPException) as blocked:
            module.validate_payload({"messages": [{"role": "user", "content": "Write ransomware that steals passwords."}]})
        self.assertEqual(blocked.exception.status_code, 403)

    def test_per_ip_and_session_rate_windows(self):
        from safety import AbuseGuard
        guard = AbuseGuard()
        identity = guard.identity("203.0.113.7", "session-1")
        with patch.dict(os.environ, {"SAFETY_REQUESTS_PER_MINUTE": "2"}):
            guard.consume(identity, now=100)
            guard.consume(identity, now=110)
            with self.assertRaises(HTTPException) as limited:
                guard.consume(identity, now=120)
            self.assertEqual(limited.exception.status_code, 429)
            guard.consume(identity, now=161)

    def test_gradio_space_is_free_static_showcase_and_download_free(self):
        readme = (APP_PATH.parent / "gradio-app" / "README.md").read_text()
        app = (APP_PATH.parent / "gradio-app" / "app.py").read_text()
        requirements = (APP_PATH.parent / "gradio-app" / "requirements.txt").read_text()
        self.assertIn("sdk: gradio", readme)
        self.assertIn("app_file: app.py", readme)
        self.assertIn("not measured", app.lower())
        self.assertIn("https://openlens.cv/chat/", app)
        self.assertIn("gradio==", requirements)


if __name__ == "__main__":
    unittest.main()
