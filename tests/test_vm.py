import asyncio
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from fastapi import FastAPI, HTTPException
from backend.vm.instabox_home import HomeVM
from backend.vm.routes import create_router


class VMTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory(dir=Path(__file__).resolve().parents[1])
        self.addCleanup(self.tmp.cleanup)
        self.env = patch.dict(os.environ, {"INSTABOX_API_KEY": "test-cloud-key", "VM_OWNER_SECRET": "a" * 64})
        self.env.start()
        self.addCleanup(self.env.stop)
        self.requests = []

    def vm(self, handler=None):
        def serve(request):
            self.requests.append(request)
            return handler(request) if handler else httpx.Response(200, json={})
        return HomeVM(Path(self.tmp.name) / "state.json", client_factory=lambda **kw: httpx.AsyncClient(
            transport=httpx.MockTransport(serve), **kw))

    async def test_all_routes_require_owner_key_before_cloud_calls(self):
        vm = self.vm()
        app = FastAPI()
        app.include_router(create_router(vm))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            for method, path, body in [("GET", "status", None), ("POST", "start", {}), ("POST", "stop", {}),
                    ("POST", "stream", {}), ("GET", "screenshot", None), ("GET", "download?path=/data/home/", None),
                    ("POST", "desktop", {"action": "click"})]:
                for key in ["", "wrong"]:
                    response = await client.request(method, "/api/vm/" + path, headers={"X-VM-Owner-Key": key}, json=body)
                    self.assertIn(response.status_code, [401, 403])
            self.assertFalse(self.requests)

    async def test_authorized_status(self):
        vm = self.vm(lambda request: httpx.Response(200, json={"machines": []}))
        app = FastAPI()
        app.include_router(create_router(vm))
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=app), base_url="http://test") as client:
            result = await client.get("/api/vm/status", headers={"X-VM-Owner-Key": "a" * 64})
            self.assertEqual(result.status_code, 200)
            self.assertEqual(result.json()["state"], "Sleeping")
            self.assertNotIn("test-cloud-key", result.text)

    async def test_operation_long_poll_and_terminal_results(self):
        steps = iter([{"id": "op_1", "machineId": "m_1", "type": "create", "state": "running"},
                      {"id": "op_1", "machineId": "m_1", "type": "create", "state": "succeeded"}])
        vm = self.vm(lambda request: httpx.Response(200, json=next(steps)))
        result = await vm._operation({"id": "op_1", "machineId": "m_1", "type": "create", "state": "queued"})
        self.assertEqual(result["state"], "succeeded")
        self.assertEqual(vm.machine_id, "m_1")
        self.assertEqual(len(self.requests), 2)
        self.assertTrue(all(request.url.params["wait"] == "25s" for request in self.requests))
        await vm._operation(result)
        self.assertEqual(len(self.requests), 2)
        with self.assertRaises(HTTPException):
            await vm._operation({"id": "op_2", "machineId": "m_1", "type": "create", "state": "failed", "error": {}})

    async def test_wake_machine_is_not_polled_as_operation(self):
        vm = self.vm()
        machine = {"id": "m_1", "name": "openlens-home", "state": "running"}
        self.assertEqual(await vm._operation(machine), machine)
        self.assertFalse(self.requests)

    async def test_cooldown_capacity_and_quota(self):
        for status, code in [(409, "machine_cooldown"), (503, "no_capacity"), (429, "quota_exceeded")]:
            vm = self.vm(lambda request: httpx.Response(status, json={"error": {"code": code}}, headers={"Retry-After": "75"}))
            with self.assertRaises(HTTPException) as error:
                await vm._request("POST", "/machines/m_1/wake", body={}, mutating=True)
            self.assertEqual(error.exception.status_code, status)
            if status == 409:
                self.assertEqual(error.exception.headers["Retry-After"], "75")
                self.assertGreater(vm.cooldown_until, vm.clock())

    async def test_unique_mutation_keys_and_paginated_lookup(self):
        def serve(request):
            if request.method == "POST":
                return httpx.Response(200, json={})
            if request.url.params.get("cursor") == "page2":
                return httpx.Response(200, json={"machines": [{"id": "m_1", "name": "openlens-home"}]})
            return httpx.Response(200, json={"machines": [], "nextCursor": "page2"})
        vm = self.vm(serve)
        self.assertEqual((await vm._machine())["id"], "m_1")
        await vm._request("POST", "/a", mutating=True)
        await vm._request("POST", "/b", mutating=True)
        self.assertNotEqual(self.requests[-1].headers["Idempotency-Key"], self.requests[-2].headers["Idempotency-Key"])

    async def test_stream_output_and_remote_cancellation(self):
        closed = asyncio.Event()
        started = asyncio.Event()
        class Stream(httpx.AsyncByteStream):
            async def __aiter__(self):
                yield b'event: stdout\ndata: {"data":"hello"}\n\n'
                started.set()
                await asyncio.Event().wait()
            async def aclose(self):
                closed.set()
        vm = self.vm(lambda request: httpx.Response(200, headers={"Content-Type": "text/event-stream"}, stream=Stream()))
        callback = AsyncMock()
        task = asyncio.create_task(vm._exec_stream("sleep 300", cwd="/data/home", timeout=300, on_output=callback))
        await started.wait()
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        self.assertTrue(closed.is_set())
        callback.assert_awaited_once_with("stdout", "hello")

    async def test_bash_result_is_bounded(self):
        vm = self.vm()
        vm._exec = AsyncMock(return_value={"exitCode": 0, "stdout": "x" * 20000, "stderr": "y" * 20000})
        result = await vm.bash("uname -a")
        self.assertLessEqual(len(result["stdout"]) + len(result["stderr"]), 12288)
        with self.assertRaises(HTTPException):
            await vm.bash("pwd", cwd="/data/home-escape")

    async def test_download_rejects_escape(self):
        vm = self.vm()
        vm._machine = AsyncMock(return_value={"id": "m_1", "state": "running"})
        vm._request = AsyncMock(return_value={"path": "/etc/passwd", "type": "file"})
        with self.assertRaises(HTTPException) as error:
            await vm.download("/data/home/link")
        self.assertEqual(error.exception.status_code, 403)

    async def test_human_takeover_pauses_bash_until_handback(self):
        vm = self.vm()
        vm.machine_id = "m_1"
        human = True
        checked = asyncio.Event()
        async def request(*args, **kwargs):
            checked.set()
            return {"controller": "human" if human else "agent"}
        vm._request = request
        vm._exec = AsyncMock(return_value={"exitCode": 0, "stdout": "Linux"})
        task = asyncio.create_task(vm.bash("uname -a"))
        await asyncio.wait_for(checked.wait(), 1)
        self.assertFalse(task.done())
        vm._exec.assert_not_awaited()
        human = False
        result = await asyncio.wait_for(task, 2)
        self.assertEqual(result["stdout"], "Linux")

    async def test_waiting_takeover_is_cancellable_without_running_command(self):
        vm = self.vm()
        vm.machine_id = "m_1"
        checked = asyncio.Event()
        async def request(*args, **kwargs):
            checked.set()
            return {"controller": "human"}
        vm._request = request
        vm._exec = AsyncMock()
        task = asyncio.create_task(vm.bash("touch /data/home/should-not-run"))
        await asyncio.wait_for(checked.wait(), 1)
        task.cancel()
        with self.assertRaises(asyncio.CancelledError):
            await task
        vm._exec.assert_not_awaited()
        self.assertFalse(vm.action_lock.locked())

    async def test_takeover_waits_for_current_action_then_blocks_desktop(self):
        vm = self.vm()
        vm.machine_id = "m_1"
        started, release = asyncio.Event(), asyncio.Event()
        human = False
        async def request(*args, **kwargs):
            nonlocal human
            action = kwargs.get("body", {}).get("action")
            if action == "takeover":
                human = True
            elif action == "handback":
                human = False
            return {"controller": "human" if human else "agent"}
        async def execute(*args, **kwargs):
            started.set()
            await release.wait()
            return {"exitCode": 0}
        vm._request = request
        vm._machine = AsyncMock(return_value={"id": "m_1", "state": "running"})
        vm._exec = AsyncMock(side_effect=execute)
        command = asyncio.create_task(vm.bash("uname -a"))
        await started.wait()
        takeover = asyncio.create_task(vm.desktop_action("takeover"))
        await asyncio.sleep(0)
        self.assertFalse(takeover.done())
        release.set()
        await command
        await takeover
        click = asyncio.create_task(vm.desktop_action("click", x=100, y=200))
        await asyncio.sleep(0)
        self.assertFalse(click.done())
        self.assertEqual(vm._exec.await_count, 1)
        await vm.desktop_action("handback")
        await asyncio.wait_for(click, 2)
        self.assertEqual(vm._exec.await_count, 2)


class AgentTests(unittest.IsolatedAsyncioTestCase):
    async def test_text_only_vision_bridge(self):
        from backend.vm.agent import vision_summary
        from backend import server
        route = type("Route", (), {"base_url": "https://vision.invalid/v1", "api_key": "private"})()
        response = httpx.Response(200, json={"choices": [{"message": {"content": "Button at 100,200"}}]}, request=httpx.Request("POST", "https://vision.invalid"))
        client = type("Client", (), {"post": AsyncMock(return_value=response)})()
        with patch.object(server.nvidia_models, "route", return_value=route), patch.object(server.nvidia_models, "admit", new=AsyncMock()):
            text = await vision_summary(client, {"mime_type": "image/png", "data": "AA=="})
        self.assertIn("100,200", text)
        payload = client.post.call_args.kwargs["json"]
        self.assertEqual(payload["messages"][0]["content"][1]["type"], "image_url")

    async def test_vm_enqueue_and_ticket_reads_require_owner(self):
        from backend import server
        vm = server.home_vm
        with patch.object(vm, "api_key", "test"), patch.object(vm, "owner_secret", "a" * 64):
            async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://test") as client:
                response = await client.post("/enqueue", json={"messages": [{"role": "user", "content": "uname -a"}], "model": "fast", "vm_mode": True, "client_id": "vm-auth-test"})
                self.assertEqual(response.status_code, 401)
                payload = server.EnqueueRequest(messages=[server.Message(role="user", content="test")], model="fast", vm_mode=True, client_id="test")
                job = server.Job("vmtest", "test", "test", payload)
                server.manager.jobs[job.id] = job
                try:
                    for method, endpoint, body in [("GET", "/stream/vmtest", None), ("GET", "/events/vmtest", None), ("DELETE", "/jobs/vmtest", None), ("POST", "/jobs/vmtest/control", {"action": "pause"})]:
                        response = await client.request(method, endpoint, json=body)
                        self.assertEqual(response.status_code, 401)
                finally:
                    server.manager.jobs.pop(job.id, None)

