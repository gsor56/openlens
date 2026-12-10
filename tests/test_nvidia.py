import json
import re
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient
import httpx

from backend import inference, nvidia, server


CHAT = "nvidia/nemotron-3.5-bolt-e4b"
EMBED = "nvidia/nemotron-3.5-embed-1b"
KEY = "nvapi-fixture-not-a-real-secret"


class NvidiaRoutes(unittest.TestCase):
    def test_catalog_has_a_presentation_for_every_provider_model(self):
        data = nvidia.load_catalog()
        self.assertRegex(data["checked_on"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertGreater(len(data["models"]), 25)
        self.assertEqual(len({model["id"] for model in data["models"]}), len(data["models"]))
        for model in data["models"]:
            self.assertTrue(model["description"] and model["mark"])
            self.assertTrue(all(re.fullmatch(r"#[0-9a-f]{6}", model[name]) for name in ("accent", "halo")))
        self.assertEqual(nvidia.NvidiaModels(key=KEY).route(nvidia.PREFIX + CHAT).base_url, nvidia.BASE_URL)

    def test_key_is_optional_and_specialized_models_are_not_chat_routes(self):
        unconfigured = nvidia.NvidiaModels(key="")
        views = {row["id"]: row for row in unconfigured.views()}
        self.assertEqual(views[nvidia.PREFIX + CHAT]["status"], "setup")
        self.assertTrue(all(not row["ready"] for row in views.values()))
        routes = nvidia.NvidiaModels(key=KEY)
        live = {row["id"]: row for row in routes.views()}
        intermittent = "nvidia:z-ai/glm-5.3-flash"
        self.assertTrue(live[intermittent]["ready"])
        self.assertEqual(live[intermittent]["status"], "intermittent")
        self.assertEqual(routes.route(intermittent).model, "z-ai/glm-5.3-flash")
        for selection, code in ((CHAT, 422), (nvidia.PREFIX + EMBED, 503), ("nvidia:unknown/model", 422),
                                ("nvidia:moonshotai/kimi-k3.1-pro", 503)):
            with self.assertRaises(nvidia.NvidiaError) as error:
                routes.route(selection)
            self.assertEqual(error.exception.status_code, code)
        self.assertNotIn(KEY, json.dumps(routes.views()))
        self.assertNotIn(KEY, repr(routes.route(nvidia.PREFIX + CHAT)))

    def test_rate_limit_expires_but_confirmed_gone_state_persists(self):
        now = [0.0]
        routes = nvidia.NvidiaModels(key=KEY, clock=lambda: now[0])
        routes.per_minute = 1
        routes.reserve(CHAT)
        with self.assertRaises(nvidia.NvidiaError) as error:
            routes.reserve(CHAT)
        self.assertEqual(error.exception.status_code, 429)
        state = lambda model: next(row["status"] for row in routes.views() if row["id"] == nvidia.PREFIX + model)
        self.assertEqual(state(CHAT), "busy")
        now[0] += 60
        self.assertEqual(state(CHAT), "working")
        routes.rejected(CHAT, 404)
        self.assertEqual(state(CHAT), "unavailable")
        routes.rejected(CHAT, 410)
        now[0] += 86400
        self.assertEqual(state(CHAT), "deprecated")

    def test_enqueue_reports_the_selected_route_and_does_not_fallback_for_unavailable_models(self):
        with patch.object(server, "nvidia_models", nvidia.NvidiaModels(key=KEY)), \
             patch.object(server, "manager", server.QueueManager()), patch.object(server, "API_SECRET", ""), \
             patch.object(server, "model_runtime") as local:
            local.managed = True
            local.ready = False
            client = TestClient(server.app)
            payload = {"messages": [{"role": "user", "content": "Say hello."}], "client_id": "hosted-qa"}
            working = client.post("/enqueue", json={**payload, "model": nvidia.PREFIX + CHAT})
            self.assertEqual(working.status_code, 200)
            self.assertEqual(working.json()["model_id"], nvidia.PREFIX + CHAT)
            self.assertEqual(client.post("/enqueue", json={**payload, "model": nvidia.PREFIX + EMBED}).status_code, 503)
            self.assertEqual(client.post("/enqueue", json={**payload, "model": "nvidia:unknown/model"}).status_code, 422)


class NvidiaStream(unittest.IsolatedAsyncioTestCase):
    async def test_hosted_provider_gets_its_own_bearer_and_streams_answer(self):
        choices = [{"delta": {"reasoning_content": "checking"}},
                   {"delta": {"content": "Bonjour"}}, {"delta": {}, "finish_reason": "stop"}]

        def hosted(request):
            self.assertEqual(str(request.url), nvidia.BASE_URL + "/chat/completions")
            self.assertEqual(request.headers["authorization"], "Bearer " + KEY)
            payload = json.loads(request.content)
            self.assertEqual(payload["model"], CHAT)
            self.assertTrue(payload["stream"])
            self.assertGreaterEqual(payload["max_tokens"], 256)
            self.assertNotIn("chat_template_kwargs", payload)
            result = "".join("data: " + json.dumps({"choices": [choice]}) + "\n\n" for choice in choices)
            return httpx.Response(200, text=result + "data: [DONE]\n\n")

        models = nvidia.NvidiaModels(key=KEY)
        with patch.object(server, "nvidia_models", models):
            async with httpx.AsyncClient(transport=httpx.MockTransport(hosted)) as client:
                output = [part async for part in server.model_completion(client, [{"role": "user", "content": "Hello"}],
                          "", upstream=models.route(nvidia.PREFIX + CHAT), thought_tokens=0, answer_tokens=48, temperature=.2)]
        self.assertEqual(output, [("thinking", "checking"), ("content", "Bonjour")])
        self.assertEqual(len(models.minute), 1)

    async def test_empty_answer_reports_unavailable_instead_of_success(self):
        def hosted(request):
            return httpx.Response(200, text='data: {"choices":[{"delta":{"reasoning":"test"}}]}\n\ndata: [DONE]\n\n')

        models = nvidia.NvidiaModels(key=KEY)
        with patch.object(server, "nvidia_models", models):
            async with httpx.AsyncClient(transport=httpx.MockTransport(hosted)) as client:
                stream = server.model_completion(client, [{"role": "user", "content": "Hello"}], "",
                            upstream=inference.Upstream(nvidia.BASE_URL, CHAT, KEY, service="nvidia"),
                            thought_tokens=0, answer_tokens=48, temperature=.2)
                self.assertEqual(await anext(stream), ("thinking", "test"))
                with self.assertRaises(nvidia.NvidiaError):
                    await anext(stream)
        self.assertEqual(next(row["status"] for row in models.views() if row["id"] == nvidia.PREFIX + CHAT), "unavailable")
