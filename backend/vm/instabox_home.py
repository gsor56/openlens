"""Owner-only manager for OpenLens's persistent InstaBox home sandbox."""
from __future__ import annotations

import asyncio
from contextlib import asynccontextmanager
import json
import os
import shlex
import time
import uuid
from pathlib import Path
from urllib.parse import quote

import httpx
from fastapi import HTTPException


_runtime_credentials = Path(__file__).resolve().parents[2] / "runtime" / "secrets" / ".openlens-vm.json"
try:
    if _runtime_credentials.is_file() and not _runtime_credentials.is_symlink():
        if os.name == "posix":
            _runtime_credentials.chmod(0o600)
        _credentials = json.loads(_runtime_credentials.read_text(encoding="utf-8"))
        for _name in ("INSTABOX_API_KEY", "INSTABOX_API_URL", "INSTABOX_MACHINE_NAME", "VM_OWNER_SECRET"):
            if isinstance(_credentials.get(_name), str):
                os.environ.setdefault(_name, _credentials[_name])
except (OSError, ValueError, TypeError):
    pass


class InstaBoxError(HTTPException):
    pass


class HomeVM:
    def __init__(self, state_path: Path, *, client_factory=httpx.AsyncClient, clock=time.time):
        self.api_url = os.getenv("INSTABOX_API_URL", "https://api.instabox.sh").rstrip("/")
        self.api_url = self.api_url.removesuffix("/v1") + "/v1"
        self.api_key = os.getenv("INSTABOX_API_KEY", "").strip()
        self.name = os.getenv("INSTABOX_MACHINE_NAME", "openlens-home").strip() or "openlens-home"
        self.owner_secret = os.getenv("VM_OWNER_SECRET", "")
        self.state_path = state_path
        self.client_factory = client_factory
        self.clock = clock
        self.lock = asyncio.Lock()
        self.action_lock = asyncio.Lock()
        self.machine_id = ""
        self.cooldown_until = 0.0
        self._read_state()

    def _read_state(self):
        try:
            state = json.loads(self.state_path.read_text(encoding="utf-8"))
            self.machine_id = str(state.get("machine_id", ""))
            self.cooldown_until = float(state.get("cooldown_until", 0))
        except (OSError, ValueError, TypeError):
            pass

    def _write_state(self):
        self.state_path.parent.mkdir(parents=True, exist_ok=True)
        temporary = self.state_path.with_suffix(".tmp")
        temporary.write_text(json.dumps({"machine_id": self.machine_id,
                                         "cooldown_until": self.cooldown_until}), encoding="utf-8")
        temporary.replace(self.state_path)

    def require_configured(self):
        if not self.owner_secret or not self.api_key:
            raise HTTPException(503, "VM service is not configured.")

    def _client(self):
        return self.client_factory(timeout=httpx.Timeout(45, connect=8), trust_env=False, follow_redirects=False)

    async def _request(self, method: str, path: str, *, body=None, params=None, mutating=False):
        self.require_configured()
        headers = {"X-API-Key": self.api_key, "Accept": "application/json"}
        if mutating:
            headers["Idempotency-Key"] = str(uuid.uuid4())
        try:
            async with self._client() as client:
                response = await client.request(method, self.api_url + path, headers=headers, json=body, params=params)
        except httpx.HTTPError:
            raise HTTPException(502, "InstaBox is temporarily unreachable.") from None
        try:
            data = response.json() if response.content else {}
        except ValueError:
            data = {}
        if response.is_error:
            error = data.get("error", data.get("detail", data)) if isinstance(data, dict) else {}
            code = error.get("code", "") if isinstance(error, dict) else ""
            message = error.get("message", "") if isinstance(error, dict) else str(error)
            if response.status_code == 409 and code == "machine_cooldown":
                retry = response.headers.get("retry-after", "60")
                try:
                    self.cooldown_until = self.clock() + max(1, int(float(retry)))
                    self._write_state()
                except (ValueError, OSError):
                    pass
                raise HTTPException(409, "Sandbox is cooling down.", headers={"Retry-After": retry}) from None
            if response.status_code == 503 and code == "no_capacity":
                raise HTTPException(503, "No InstaBox capacity is available right now.") from None
            if response.status_code == 429 and code == "quota_exceeded":
                raise HTTPException(429, "The InstaBox sandbox quota has been reached.") from None
            raise HTTPException(response.status_code if 400 <= response.status_code < 600 else 502,
                                f"InstaBox request failed (HTTP {response.status_code}).") from None
        return data

    async def _list_machines(self):
        rows = []
        cursor = None
        for _ in range(20):
            params = {"limit": 100}
            if cursor:
                params["cursor"] = cursor
            result = await self._request("GET", "/machines", params=params)
            items = result.get("machines", result.get("items", [])) if isinstance(result, dict) else result
            if isinstance(items, list):
                rows.extend(items)
            cursor = result.get("nextCursor") if isinstance(result, dict) else None
            if not cursor:
                break
        return rows

    async def _machine(self):
        if self.machine_id:
            try:
                return await self._request("GET", f"/machines/{quote(self.machine_id, safe='')}")
            except HTTPException as error:
                if error.status_code != 404:
                    raise
                self.machine_id = ""
        machine = next((row for row in await self._list_machines()
                        if str(row.get("name", "")).casefold() == self.name.casefold()), None)
        if machine:
            self.machine_id = str(machine.get("id", ""))
            self._write_state()
        return machine

    async def _operation(self, result):
        if not isinstance(result, dict):
            return result
        operation_id = result.get("id") if result.get("type") and result.get("machineId") else None
        if not operation_id:
            return result
        if result.get("state") == "succeeded":
            if machine_id := result.get("machineId"):
                self.machine_id = str(machine_id)
                self._write_state()
            return result
        if result.get("state") == "failed":
            err = result.get("error") or {}
            code = err.get("code", "") if isinstance(err, dict) else ""
            if code == "no_capacity":
                raise HTTPException(503, "No InstaBox capacity is available right now.")
            if code == "quota_exceeded":
                raise HTTPException(429, "The InstaBox sandbox quota has been reached.")
            raise HTTPException(502, "InstaBox operation failed.")
        deadline = self.clock() + 1200
        while self.clock() < deadline:
            operation = await self._request("GET", f"/operations/{quote(str(operation_id), safe='')}",
                                            params={"wait": "25s"})
            state = str(operation.get("state", "")).lower()
            if state == "succeeded":
                if machine_id := operation.get("machineId"):
                    self.machine_id = str(machine_id)
                    self._write_state()
                return operation
            if state == "failed":
                err = operation.get("error") or {}
                code = err.get("code", "") if isinstance(err, dict) else ""
                message = err.get("message", "") if isinstance(err, dict) else str(err)
                if code == "no_capacity":
                    raise HTTPException(503, "No InstaBox capacity is available right now.")
                if code == "quota_exceeded":
                    raise HTTPException(429, "The InstaBox sandbox quota has been reached.")
                raise HTTPException(502, "InstaBox operation failed.")
        raise HTTPException(504, "InstaBox operation is still in progress. Check VM status before retrying.")

    def _status(self, machine=None, desktop=None):
        machine = machine or {}
        raw = str(machine.get("state", "stopped")).lower()
        now = self.clock()
        cooldown = self.cooldown_until if self.cooldown_until > now else 0
        if not cooldown and machine.get("cooldownUntil"):
            try:
                from datetime import datetime
                cooldown = datetime.fromisoformat(str(machine["cooldownUntil"]).replace("Z", "+00:00")).timestamp()
                if cooldown <= now:
                    cooldown = 0
            except (ValueError, TypeError, OSError):
                cooldown = 0
        state = "Cooldown" if cooldown else "Waking" if raw in {"creating", "starting", "resuming", "queued"} else (
            "Live" if raw == "running" else "Sleeping")
        return {"state": state, "machine_id": self.machine_id or machine.get("id"),
                "name": self.name, "desktop_running": bool((desktop or {}).get("running")),
                "controller": (desktop or {}).get("controller"),
                "max_run_minutes": machine.get("maxRunMinutes"),
                "cooldown_until": cooldown or machine.get("cooldownUntil")}

    async def status(self):
        async with self.lock:
            machine = await self._machine()
            desktop = {}
            if machine and str(machine.get("state", "")).lower() == "running":
                desktop = await self._request("POST", f"/machines/{quote(self.machine_id, safe='')}/desktop",
                                              body={"action": "status"}, mutating=True)
            return self._status(machine, desktop)

    async def start(self):
        async with self.lock:
            machine = await self._machine()
            if machine is None:
                operation = await self._request("POST", "/machines", mutating=True, body={
                    "name": self.name, "templateId": "agent-browser",
                    "autoSuspendAfterSeconds": 1800, "desiredState": "running"})
                if operation.get("machineId") or operation.get("id"):
                    self.machine_id = str(operation.get("machineId") or operation.get("id"))
                    self._write_state()
                operation = await self._operation(operation)
                self.machine_id = str(operation.get("machineId", self.machine_id))
            else:
                self.machine_id = str(machine.get("id", self.machine_id))
                state = str(machine.get("state", "")).lower()
                if machine.get("operationId"):
                    await self._operation({"id": machine["operationId"], "machineId": self.machine_id, "state": "running", "type": "start"})
                    machine = await self._request("GET", f"/machines/{quote(self.machine_id, safe='')}")
                    state = str(machine.get("state", "")).lower()
                if state in {"paused", "suspended"} or machine.get("autoSuspendedAt"):
                    route = "wake" if machine.get("autoSuspendedAt") else "resume"
                    result = await self._request("POST", f"/machines/{quote(self.machine_id, safe='')}/{route}", body={}, mutating=True)
                    await self._operation(result)
                elif state in {"stopped", "created"}:
                    result = await self._request("POST", f"/machines/{quote(self.machine_id, safe='')}/start", body={}, mutating=True)
                    await self._operation(result)
            machine = await self._request("GET", f"/machines/{quote(self.machine_id, safe='')}")
            desktop = await self._ensure_desktop()
            self.cooldown_until = 0
            self._write_state()
            return self._status(machine, desktop)

    async def _ensure_desktop(self):
        base = f"/machines/{quote(self.machine_id, safe='')}/desktop"
        desktop = await self._request("POST", base, body={"action": "status"}, mutating=True)
        if not desktop.get("installed") and not desktop.get("installing"):
            desktop = await self._request("POST", base, body={"action": "install"}, mutating=True)
            for _ in range(150):
                if desktop.get("installed") or desktop.get("failed"):
                    break
                await asyncio.sleep(2)
                desktop = await self._request("POST", base, body={"action": "status"}, mutating=True)
        if desktop.get("failed"):
            raise HTTPException(502, "The VM desktop installation failed.")
        if not desktop.get("installed"):
            raise HTTPException(202, "Desktop installation is still in progress. Retry VM status shortly.")
        if desktop.get("installed") and not desktop.get("running"):
            desktop = await self._request("POST", base, body={"action": "start"}, mutating=True)
        return desktop

    async def stop(self):
        async with self.lock:
            machine = await self._machine()
            if not machine:
                return self._status()
            self.machine_id = str(machine.get("id", self.machine_id))
            try:
                await self._request("DELETE", f"/machines/{quote(self.machine_id, safe='')}/desktop/stream", mutating=True)
            except HTTPException as error:
                if error.status_code != 404:
                    raise
            if str(machine.get("state", "")).lower() == "running":
                result = await self._request("POST", f"/machines/{quote(self.machine_id, safe='')}/suspend", body={}, mutating=True)
                await self._operation(result)
            self.cooldown_until = 0
            self._write_state()
            return self._status(await self._request("GET", f"/machines/{quote(self.machine_id, safe='')}"))

    async def stream(self, view_only=True):
        async with self.lock:
            machine = await self._machine()
            if not machine or str(machine.get("state", "")).lower() != "running":
                raise HTTPException(409, "Start the VM before opening its desktop.")
            await self._ensure_desktop()
            return await self._request("POST", f"/machines/{quote(self.machine_id, safe='')}/desktop/stream",
                                       body={"viewOnly": bool(view_only), "ttlSeconds": 3600}, mutating=True)

    async def _exec(self, command: str, *, cwd="/data/home", timeout=30, on_output=None):
        async with self.lock:
            machine = await self._machine()
            if not machine:
                raise HTTPException(409, "Start the VM first.")
            state = str(machine.get("state", "")).lower()
            if state != "running":
                if state in {"paused", "suspended"}:
                    route = "wake" if machine.get("autoSuspendedAt") else "resume"
                elif machine.get("autoSuspendedAt"):
                    route = "wake"
                else:
                    route = "start"
                result = await self._request("POST", f"/machines/{quote(self.machine_id, safe='')}/{route}", body={}, mutating=True)
                await self._operation(result)
        output = {"stdout": "", "stderr": ""}
        async def collect(kind, text):
            output[kind] = (output[kind] + text)[:6144]
            if on_output:
                await on_output(kind, text[:6144])
        result = await self._exec_stream(command, cwd=cwd, timeout=timeout, on_output=collect)
        result["stdout"] = output["stdout"] or result.get("stdout", "")
        result["stderr"] = output["stderr"] or result.get("stderr", "")
        return result

    async def _exec_stream(self, command: str, *, cwd, timeout, on_output=None):
        path = f"/machines/{quote(self.machine_id, safe='')}/exec"
        headers = {"X-API-Key": self.api_key, "Accept": "text/event-stream", "Idempotency-Key": str(uuid.uuid4())}
        try:
            async with self._client() as client:
                async with client.stream("POST", self.api_url + path, headers=headers,
                    json={"cmd": command, "cwd": cwd, "timeoutSeconds": timeout}) as response:
                    if response.is_error:
                        await response.aread()
                        try:
                            data = response.json()
                            error = data.get("error", {}) if isinstance(data, dict) else {}
                            code = error.get("code", "") if isinstance(error, dict) else ""
                            retry = response.headers.get("retry-after", "60")
                            if response.status_code == 409 and code == "machine_cooldown":
                                raise HTTPException(409, "Sandbox is cooling down.", headers={"Retry-After": retry})
                            if response.status_code == 503 and code == "no_capacity":
                                raise HTTPException(503, "No InstaBox capacity is available right now.")
                            if response.status_code == 429 and code == "quota_exceeded":
                                raise HTTPException(429, "The InstaBox sandbox quota has been reached.")
                        except ValueError:
                            pass
                        raise HTTPException(response.status_code, f"InstaBox request failed (HTTP {response.status_code}).")
                    if "text/event-stream" not in response.headers.get("content-type", ""):
                        await response.aread()
                        try:
                            return response.json()
                        except ValueError:
                            raise HTTPException(502, "InstaBox returned an invalid command result.") from None
                    event = "message"
                    data_lines = []
                    async for line in response.aiter_lines():
                        if line.startswith("event:"):
                            event = line[6:].strip()
                        elif line.startswith("data:"):
                            data_lines.append(line[5:].strip())
                        elif not line and data_lines:
                            try:
                                payload = json.loads("\n".join(data_lines))
                            except ValueError:
                                payload = {}
                            if event in {"stdout", "stderr"} and on_output and payload.get("data"):
                                await on_output(event, payload["data"])
                            elif event == "exit":
                                return payload
                            elif event == "error":
                                raise HTTPException(502, "InstaBox command stream failed.")
                            event, data_lines = "message", []
        except httpx.HTTPError:
            raise HTTPException(502, "InstaBox command stream was interrupted.") from None
        raise HTTPException(502, "InstaBox command stream ended without an exit result.")

    @asynccontextmanager
    async def agent_control(self):
        while True:
            await self.action_lock.acquire()
            try:
                desktop = await self._request("POST", f"/machines/{quote(self.machine_id, safe='')}/desktop",
                                              body={"action": "status"}, mutating=True)
                if desktop.get("controller") != "human":
                    break
            except BaseException:
                self.action_lock.release()
                raise
            self.action_lock.release()
            await asyncio.sleep(1)
        try:
            yield
        finally:
            self.action_lock.release()

    async def wait_for_agent(self):
        async with self.agent_control():
            pass

    async def bash(self, command: str, cwd="/data/home", timeout=30, on_output=None):
        async with self.agent_control():
            return await self._bash(command, cwd, timeout, on_output)

    async def _bash(self, command: str, cwd="/data/home", timeout=30, on_output=None):
        if not command.strip() or len(command.encode()) > 12000:
            raise HTTPException(422, "Command is empty or exceeds 12 KB.")
        if not cwd.startswith("/data/home") or ".." in Path(cwd).parts or (cwd != "/data/home" and not cwd.startswith("/data/home/")):
            raise HTTPException(422, "Working directory must be inside /data/home.")
        root_command = "sudo -n bash -lc " + shlex.quote("cd " + shlex.quote(cwd) + " && " + command)
        result = await self._exec(root_command, cwd="/data/home", timeout=max(1, min(600, int(timeout))), on_output=on_output)
        return {"exitCode": result.get("exitCode", 255), "stdout": result.get("stdout", "")[:6144],
                "stderr": result.get("stderr", "")[:6144], "timedOut": bool(result.get("timedOut")),
                "oomKilled": bool(result.get("oomKilled"))}

    async def desktop_action(self, action: str, *, x=None, y=None, text=None, key=None, url=None):
        machine = await self._machine()
        if not machine:
            raise HTTPException(409, "Start the VM first.")
        if action in {"takeover", "handback"}:
            async with self.action_lock:
                return await self._request("POST", f"/machines/{quote(self.machine_id, safe='')}/desktop",
                                       body={"action": action}, mutating=True)
        async with self.agent_control():
            return await self._desktop_action(action, x=x, y=y, text=text, key=key, url=url)

    async def _desktop_action(self, action: str, *, x=None, y=None, text=None, key=None, url=None):
        prefix = "export DISPLAY=:1; "
        if action == "screenshot":
            path = "/tmp/openlens-desktop.png"
            script = ("set -e; if command -v import >/dev/null; then import -window root " + shlex.quote(path) +
                      "; elif command -v scrot >/dev/null; then scrot " + shlex.quote(path) +
                      "; elif command -v gnome-screenshot >/dev/null; then gnome-screenshot -f " + shlex.quote(path) +
                      "; else exit 127; fi")
            result = await self._exec(prefix + script, cwd="/data/home", timeout=15)
            if result.get("exitCode") != 0:
                raise HTTPException(502, "Could not capture the VM desktop.")
            async with self._client() as client:
                response = await client.get(self.api_url + f"/machines/{quote(self.machine_id, safe='')}/files/content",
                                            headers={"X-API-Key": self.api_key}, params={"path": path})
                if response.is_error:
                    raise HTTPException(response.status_code, "Could not read the VM desktop screenshot.")
                if len(response.content) > 4_000_000:
                    raise HTTPException(413, "VM screenshot exceeds the 4 MB limit.")
                import base64
                return {"mime_type": "image/png",
                        "data": base64.b64encode(response.content).decode("ascii")}
        if action == "open":
            if not url or not url.startswith(("https://", "http://")):
                raise HTTPException(422, "Provide an HTTP or HTTPS URL.")
            command = "xdg-open " + shlex.quote(url) + " >/dev/null 2>&1 &"
        elif action == "click":
            if x is None or y is None or not (0 <= x <= 2560 and 0 <= y <= 1600):
                raise HTTPException(422, "Click coordinates are outside the desktop bounds.")
            command = f"xdotool mousemove {int(x)} {int(y)} click 1"
        elif action == "type":
            if not isinstance(text, str) or len(text) > 2000:
                raise HTTPException(422, "Text must be at most 2,000 characters.")
            command = "xdotool type --clearmodifiers -- " + shlex.quote(text)
        elif action == "press":
            if not isinstance(key, str) or not __import__("re").fullmatch(r"[A-Za-z0-9_+.-]{1,40}", key):
                raise HTTPException(422, "Invalid key name.")
            command = "xdotool key --clearmodifiers " + shlex.quote(key)
        else:
            raise HTTPException(422, "Unknown desktop action.")
        result = await self._exec(prefix + command, cwd="/data/home", timeout=15)
        return {"exitCode": result.get("exitCode", 255), "stdout": result.get("stdout", "")[:1000],
                "stderr": result.get("stderr", "")[:1000]}

    async def download(self, path: str):
        requested = Path(path)
        if not path.startswith("/data/home/") or ".." in requested.parts:
            raise HTTPException(403, "Downloads are limited to /data/home.")
        machine = await self._machine()
        if not machine:
            raise HTTPException(409, "Start the VM first.")
        listed = await self._request("GET", f"/machines/{quote(self.machine_id, safe='')}/files",
                                     params={"path": path})
        resolved = str(listed.get("path", path))
        if resolved != "/data/home" and (not resolved.startswith("/data/home/") or ".." in Path(resolved).parts):
            raise HTTPException(403, "Resolved workspace path is outside /data/home.")
        is_dir = listed.get("type") == "dir"
        if is_dir:
            archive = f"/tmp/openlens-{uuid.uuid4().hex}.zip"
            command = "python3 -c " + shlex.quote(
                "import pathlib,sys,zipfile; root=pathlib.Path(sys.argv[1]).resolve(); out=sys.argv[2]; z=zipfile.ZipFile(out,'w',zipfile.ZIP_DEFLATED); [z.write(p,p.relative_to(root)) for p in root.rglob('*') if p.is_file() and not p.is_symlink() and p.resolve().is_relative_to(root)]; z.close()") + " " + shlex.quote(path) + " " + shlex.quote(archive)
            result = await self._exec(command, timeout=60)
            if result.get("exitCode") != 0:
                raise HTTPException(502, "Could not zip the requested workspace folder.")
            path = archive
        async with self._client() as client:
            response = await client.get(self.api_url + f"/machines/{quote(self.machine_id, safe='')}/files/content",
                                        headers={"X-API-Key": self.api_key}, params={"path": path})
            if response.is_error:
                raise HTTPException(response.status_code, "InstaBox could not read that workspace file.")
            if len(response.content) > 100_000_000:
                raise HTTPException(413, "Workspace downloads are limited to 100 MB.")
            return response.content, response.headers.get("content-type", "application/octet-stream"), Path(path).name
