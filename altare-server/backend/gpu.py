"""Kaggle wake, tunnel lease, and inference availability."""

from __future__ import annotations

import asyncio
from contextlib import aclosing, suppress
from dataclasses import dataclass, field, replace
import hmac
import json
import logging
import os
from pathlib import Path
import re
import secrets
import shutil
import tempfile
import time
from time import time as wall_time
from urllib.parse import urlsplit
from .gpu_fsm import GPUState, BUSY

import httpx

from .inference import Upstream, upstream_completion
from .gpu_catalog import GPU_MODELS, MODEL_IDS, QWEN3, QWEN4, ROOT, checked_id
from .gpu_wake import KERNEL_TIMEOUT, KEY, STORAGE_ERRORS, WAKE_TOKEN_TTL, WakeLedger, WakeState

GPU_MODEL = GPU_MODELS[QWEN3]["name"]
PAIRING_FILE = ROOT.parent / "runtime" / "secrets" / ".gpu-shared-secret"
WAKE_CONFIG_FILE = PAIRING_FILE.with_name(".kaggle-wake.json")
WAKE_LEDGER_FILE = PAIRING_FILE.with_name("wake_tokens.sqlite3")
WAKE_OPERATOR_ONLY_FILE = PAIRING_FILE.with_name("gpu-wake-operator-only")
SLUG = re.compile(r"[a-zA-Z0-9_-]{2,64}/[a-zA-Z0-9_-]{2,96}")
TUNNEL = re.compile(r"https://[a-z0-9][a-z0-9-]{1,62}\.trycloudflare\.com")
BOOT_ESTIMATE = 90
IDLE_TIMEOUT = 900
VERIFY_INFERENCE_SEC = 60
LOGGER = logging.getLogger("uvicorn.error")


def https_origin(origin: str) -> bool:
    try:
        url = urlsplit(origin)
        return bool(url.scheme == "https" and url.hostname and not url.username and not url.password
                    and url.port in {None, 443} and not (url.path or url.query or url.fragment))
    except ValueError:
        return False


@dataclass(frozen=True)
class KaggleConfig:
    secret: str = field(repr=False, default="")
    token: str = field(repr=False, default="")
    kernel: str = ""
    dataset: str = ""
    router: str = ""
    auto_wake: bool = True
    model_kernel: str = ""
    model_id: str = QWEN3
    default_model: str = QWEN4
    qwen3_dataset: str = ""
    qwen4_dataset: str = ""
    quick_tunnel: bool = False

    def for_model(self, model_id: str):
        checked_id(model_id)
        dataset = self.qwen3_dataset if model_id == QWEN3 else self.qwen4_dataset
        return replace(self, model_id=model_id, dataset=dataset or (self.dataset if model_id == self.model_id else ""),
                       model_kernel=self.model_kernel if model_id == self.model_id else "")

    @classmethod
    def from_env(cls):
        settings = {}
        if os.name == "posix" and WAKE_CONFIG_FILE.is_file() and not WAKE_CONFIG_FILE.is_symlink():
            try:
                with os.fdopen(os.open(WAKE_CONFIG_FILE, os.O_RDONLY | os.O_NOFOLLOW), encoding="utf-8") as handle:
                    os.fchmod(handle.fileno(), 0o600)
                    data = json.loads(handle.read(8193))
                    if isinstance(data, dict) and all(isinstance(value, str) for value in data.values()):
                        settings = data
            except (OSError, ValueError):
                pass
        def setting(name, default=""):
            return os.environ.get(name, settings.get(name, default))

        secret = os.getenv("GPU_SHARED_SECRET", "")
        if not secret and os.name == "posix" and PAIRING_FILE.is_file() and not PAIRING_FILE.is_symlink():
            try:
                with os.fdopen(os.open(PAIRING_FILE, os.O_RDONLY | os.O_NOFOLLOW), encoding="ascii") as handle:
                    os.fchmod(handle.fileno(), 0o600)
                    secret = handle.read(130).strip()
            except (OSError, UnicodeError):
                secret = ""
        default = checked_id(setting("DEFAULT_GPU_MODEL", QWEN4))
        return cls(secret, setting("KAGGLE_API_TOKEN"), setting("KAGGLE_KERNEL_SLUG"), setting("KAGGLE_MODEL_DATASET"),
                   setting("ALTARE_PUBLIC_URL").rstrip("/"), setting("KAGGLE_AUTO_WAKE", "1") == "1",
                   setting("KAGGLE_MODEL_KERNEL"), checked_id(setting("GPU_MODEL_ID", default)), default,
                   setting("KAGGLE_QWEN3_DATASET"), setting("KAGGLE_QWEN4_DATASET"), os.getenv("OPENLENS_QUICK_TUNNEL") == "1")

    @property
    def can_register(self):
        return bool(re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", self.secret))

    @property
    def can_wake(self):
        return bool(self.token and SLUG.fullmatch(self.kernel) and SLUG.fullmatch(self.dataset or self.model_kernel)
                    and (https_origin(self.router) or (not self.router and self.quick_tunnel)))

    def verify(self, supplied: str):
        return self.can_register and hmac.compare_digest(supplied.encode(), self.secret.encode())


def stage_kernel(config: KaggleConfig, directory: Path, wake_token: str = "") -> None:
    metadata = json.loads((ROOT / "kernel-metadata.json").read_text(encoding="utf-8"))
    datasets = list(dict.fromkeys(slug for slug in (config.dataset, config.qwen3_dataset, config.qwen4_dataset) if slug))
    if any(not SLUG.fullmatch(slug) for slug in datasets):
        raise ValueError("Invalid private GPU dataset slug.")
    metadata.update(id=config.kernel, dataset_sources=datasets,
                    kernel_sources=[config.model_kernel] if config.model_kernel and not config.dataset else [])
    source = (ROOT / "kernel.py").read_text(encoding="utf-8")
    if metadata.get("is_private") is not True or (wake_token and not KEY.fullmatch(wake_token)):
        raise ValueError("Wake staging requires a private kernel and a valid credential.")
    deployment = {"ALTARE_PUBLIC_URL": config.router, "KAGGLE_MODEL_DATASET": config.dataset,
              "GPU_MODEL_ID": checked_id(config.model_id), "models": GPU_MODELS,
              "datasets": {key: config.for_model(key).dataset for key in GPU_MODELS}}
    if not config.dataset:
        deployment["KAGGLE_MODEL_KERNEL"] = config.model_kernel
    if wake_token:
        deployment["WAKE_TOKEN"] = wake_token
    if source.count("DEPLOYMENT = {}") != 1:
        raise ValueError("Kernel deployment marker is missing or ambiguous.")
    (directory / "kernel.py").write_text(source.replace("DEPLOYMENT = {}", f"DEPLOYMENT = {deployment!r}", 1), encoding="utf-8")
    (directory / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


async def push_kernel(config: KaggleConfig, wake_token: str) -> None:
    try:
        status = await read_kaggle_status(config)
    except (OSError, TimeoutError) as error:
        raise WakePushError("Kaggle status could not be checked. GPU paused to avoid a duplicate session.", rejected=True, paused=True) from error
    if status in {"QUEUED", "RUNNING"}:
        raise ExistingKernel(status)
    if status not in {"ERROR", "CANCEL_ACKNOWLEDGED", "COMPLETE", "CANCELED", "CANCELLED"}:
        raise WakePushError("Kaggle status is unknown. GPU paused to avoid a duplicate session; check Kaggle before starting again.", rejected=True, paused=True)
    executable = shutil.which("kaggle")
    if not executable:
        raise WakePushError("The Kaggle CLI is not installed on the router.")
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "LD_LIBRARY_PATH", "LANG", "SSL_CERT_FILE")
           if key in os.environ}
    with tempfile.TemporaryDirectory(prefix="openlens-kaggle-") as temporary:
        directory = Path(temporary)
        if config.quick_tunnel and not config.router:
            config = replace(config, router=await quick_tunnel_origin())
        try:
            await asyncio.to_thread(stage_kernel, config, directory, wake_token)
        except (OSError, ValueError) as error:
            raise WakePushError("The private Kaggle payload could not be staged.") from error
        env.update(KAGGLE_API_TOKEN=config.token, KAGGLE_CONFIG_DIR=temporary, HOME=temporary)
        try:
            process = await asyncio.create_subprocess_exec(executable, "kernels", "push", "-p", temporary, "--timeout", str(KERNEL_TIMEOUT),
                env=env, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
        except OSError as error:
            raise WakePushError("The Kaggle CLI could not start on the router.") from error
        try:
            async with asyncio.timeout(75):
                output = b""
                while chunk := await process.stdout.read(4096):
                    output = (output + chunk)[-8192:]
                returncode = await process.wait()
                check_push_result(returncode, output)
        except TimeoutError as error:
            raise WakePushError("Kaggle did not confirm the push within 75 seconds.") from error
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()


class WakePushError(RuntimeError):
    def __init__(self, message, *, rejected=False, paused=False):
        super().__init__(message)
        self.rejected = rejected
        self.paused = paused


class ExistingKernel(RuntimeError):
    def __init__(self, status):
        super().__init__("Kaggle already reports " + status + "; no duplicate version submitted.")
        self.status = status


async def read_kaggle_status(config, *, quota=False):
    executable = shutil.which("kaggle")
    if not executable or not config.token:
        return "UNKNOWN"
    command = ["quota"] if quota else ["kernels", "status", config.kernel]
    process = await asyncio.create_subprocess_exec(executable, *command,
        env={**os.environ, "KAGGLE_API_TOKEN": config.token}, stdin=asyncio.subprocess.DEVNULL,
        stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    try:
        output, _ = await asyncio.wait_for(process.communicate(), 10)
        detail = re.sub(r"https?://\S+|[A-Za-z0-9_-]{32,}", "[redacted]", output.decode("utf-8", "replace").replace(config.token, "[redacted]"))[-1500:]
        LOGGER.info("Kaggle %s diagnostic (exit %d): %s", "quota" if quota else "status", process.returncode, detail)
        match = re.search(rb"\b(QUEUED|RUNNING|ERROR|CANCEL_ACKNOWLEDGED|COMPLETE|CANCELED|CANCELLED)\b", output.upper())
        return match[1].decode() if match and process.returncode == 0 else "UNKNOWN"
    finally:
        if process.returncode is None:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


async def quick_tunnel_origin() -> str:
    message = "The router's Quick Tunnel did not advertise a valid public address."
    try:
        async with httpx.AsyncClient(timeout=3, trust_env=False, follow_redirects=False) as client:
            response = await client.get("http://127.0.0.1:49312/quicktunnel")
            hostname = response.raise_for_status().json()["hostname"]
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
        raise WakePushError(message) from error
    origin = "https://" + hostname.removeprefix("https://") if isinstance(hostname, str) else ""
    if not TUNNEL.fullmatch(origin):
        raise WakePushError(message)
    return origin


def check_push_result(returncode: int, output: bytes) -> None:
    normalized = output.lower()
    if b"not valid dataset sources" in normalized:
        raise WakePushError("Kaggle did not accept the configured private datasets.", rejected=True)
    if b"maximum batch gpu session count" in normalized:
        raise WakePushError("Kaggle maximum batch GPU session count of 2 reached. GPU paused; stop the stale Kaggle batch sessions before starting another GPU.", rejected=True, paused=True)
    if not returncode and re.search(rb"(?m)^kernel version (?:\d+ )?successfully pushed\.", normalized):
        return
    if re.search(rb"\b(?:quota|resource exhausted|resource_exhausted)\b", normalized):
        raise WakePushError("Kaggle reported a quota or capacity limit.", rejected=True)
    if re.search(rb"\b(?:401|403)\s+client error\b|\b(?:unauthorized|permission denied|not authenticated)\b", normalized):
        raise WakePushError("Kaggle denied the kernel push. Check the router's account access.", rejected=True)
    raise WakePushError("Kaggle did not confirm the kernel push. Check the private kernel and Dataset access.")


@dataclass(frozen=True)
class Registration:
    upstream: Upstream
    lease: str = field(repr=False)
    started: float = field(default_factory=time.monotonic)


class GPU:
    def __init__(self, config: KaggleConfig, *, ledger_path: Path | None = None, operator_only_path: Path | None = None, state_path: Path | None = None):
        self.config = config
        self.lock = asyncio.Lock()
        self.wakes = WakeLedger(ledger_path)
        self.fsm = GPUState(state_path)
        if state_path is not None and not Path(state_path).exists():
            try:
                previous = self.wakes.state(wall_time())
                if previous.model_id:
                    phase = "WARMING_UP" if previous.boot_until is not None else "QUEUED_ON_KAGGLE"
                    self.fsm.transition(phase, model_id=previous.model_id, now=previous.issued_at)
            except STORAGE_ERRORS:
                LOGGER.warning("GPU lifecycle migration could not read the wake ledger")
        self.operator_only_path = operator_only_path
        self.registered: Registration | None = None
        self.push_task: asyncio.Task | None = None
        self.failure = ""
        self.last_check = 0.0
        self.last_inference = 0.0
        self.inflight = 0
        self.shutdown_tasks = set()

    @property
    def route(self) -> Upstream | None:
        return self.registered.upstream if self.registered else None

    @property
    def operator_only(self) -> bool:
        if self.operator_only_path is None:
            return False
        try:
            return self.operator_only_path.read_bytes().strip() != b"0"
        except FileNotFoundError:
            return False
        except OSError:
            return True

    def status(self, humans: int = 0, *, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else now
        timestamp = wall_time()
        self.fsm.tick(timestamp)
        storage_ready = True
        failure = self.failure
        try:
            wake = self.wakes.state(timestamp)
        except STORAGE_ERRORS:
            storage_ready = False
            failure = "The router's GPU wake state is unavailable."
            wake = WakeState(None, None, None, 0, 0)
        waiting = wake.model_id is not None or self.fsm.state in BUSY - {"LIVE"}
        active = MODEL_IDS[self.route.model] if self.route else None
        target = active or wake.model_id or self.fsm.data["model_id"] or self.config.default_model
        operator_only = self.operator_only
        blocked_until = max(wake.cooldown_until, wake.lease_until)
        if not active and not waiting and not failure:
            if wake.lease_until > timestamp:
                failure = "The previous GPU worker still has a reservation."
            elif wake.expired:
                failure = ("The claimed worker did not finish startup before the boot deadline." if wake.expired == "boot"
                           else "The one-time wake credential expired before the worker checked in.")
        presets = {}
        for key, spec in GPU_MODELS.items():
            can_wake = self.config.for_model(key).can_wake
            state = "live" if key == active else "waking" if waiting and key == target else "sleeping" if can_wake else "pending"
            presets[key] = {"state": state, "wake_available": can_wake and storage_ready and not operator_only and not active and not waiting
                            and timestamp >= blocked_until, "context": spec["context"]}
        phase = self.fsm.state
        labels = {"SLEEPING": "Sleeping", "QUEUED_ON_KAGGLE": "Queued on Kaggle (waiting for free T4)",
                  "BOOTING": "Booting & loading model (~4-5 min for Qwen4 / ~2-3 min for Qwen3)",
                  "WARMING_UP": "Warming up GPU...", "LIVE": "Live", "COOLDOWN": "Cooling down (60s)"}
        queued_since = self.fsm.data["queued_since"]
        queued_elapsed = max(0, int(timestamp - queued_since)) if queued_since is not None else None
        label = labels[phase]
        if phase == "QUEUED_ON_KAGGLE" and queued_elapsed is not None:
            label += f" · {queued_elapsed // 60}m {queued_elapsed % 60}s elapsed"
        elif self.fsm.data["manual_stop_hold"] and phase in {"SLEEPING", "COOLDOWN"}:
            label = "Paused" if phase == "SLEEPING" else "Paused · cooling down"
        notice = self.fsm.data["reason"] if self.fsm.data["manual_stop_hold"] else failure or self.fsm.data["reason"]
        return {"state": phase, "phase_label": label, "manual_stop_hold": self.fsm.data["manual_stop_hold"], "queued_elapsed_sec": queued_elapsed,
                "model": GPU_MODELS[target]["name"], "active_model": self.route.model if self.route else None,
                "model_id": target, "active_model_id": active, "default_model": self.config.default_model, "presets": presets,
                "devices": "2× T4" if self.registered else None, "wake_available": presets[target]["wake_available"],
                "boot_elapsed_sec": max(0, int(timestamp - wake.issued_at)) if wake.issued_at is not None else None,
                "boot_claimed": wake.boot_until is not None,
                "uptime_sec": max(0, int(now - self.registered.started)) if self.registered else None,
                "idle_remaining_sec": max(0, min(IDLE_TIMEOUT, int(IDLE_TIMEOUT - (now - self.last_inference))))
                if self.registered and not humans and not self.inflight else None,
                "retry_after_sec": max(0, int(blocked_until - timestamp + 0.999)) if not active else 0, "notice": notice or None,
                "automatic_wake": self.config.auto_wake and not operator_only and not self.fsm.data["manual_stop_hold"] and self.config.for_model(self.config.default_model).can_wake,
                "wake_token_ttl_sec": WAKE_TOKEN_TTL}

    async def wake(self, *, automatic=False, model_id=None) -> bool:
        config = self.config.for_model(model_id or self.config.default_model)
        async with self.lock:
            timeout_reason = self.fsm.tick(wall_time())
            if timeout_reason:
                self.fail(timeout_reason)
            if self.fsm.state in BUSY:
                return False
            if not automatic:
                self.fsm.data["manual_stop_hold"] = False
                self.fsm.save()
            if automatic and (self.fsm.state != "SLEEPING" or self.fsm.data["manual_stop_hold"]):
                return False
            if (not config.can_wake or (automatic and (not config.auto_wake or self.operator_only)) or self.registered
                    or (self.push_task and not self.push_task.done())):
                return False
            wake_token = secrets.token_urlsafe(32)
            try:
                if not self.wakes.issue(wake_token, config.model_id, wall_time()):
                    return False
            except STORAGE_ERRORS as error:
                self.failure = "The router could not persist the GPU wake credential."
                LOGGER.error("Kaggle wake not submitted: model=%s storage=%s", config.model_id, type(error).__name__)
                return False
            self.failure = ""
            self.fsm.transition("QUEUED_ON_KAGGLE", model_id=config.model_id, now=wall_time())
            self.push_task = asyncio.create_task(self.push(config, wake_token))
            return True

    async def push(self, config: KaggleConfig, wake_token: str) -> None:
        started = time.monotonic()
        try:
            await push_kernel(config, wake_token)
            LOGGER.info("Kaggle push accepted: model=%s, %.1fs", config.model_id, time.monotonic() - started)
        except ExistingKernel as error:
            async with self.lock:
                if not self.registered:
                    self.wakes.terminate(wall_time(), cooldown=0)
                    self.failure = str(error)
                    self.fsm.transition("QUEUED_ON_KAGGLE" if error.status == "QUEUED" else "BOOTING", reason=self.failure, model_id=config.model_id)
            LOGGER.info("%s", error)
        except (OSError, RuntimeError, ValueError, httpx.HTTPError, TimeoutError) as error:
            failure = str(error) if isinstance(error, WakePushError) else "The router could not prepare the Kaggle wake."
            LOGGER.warning("Kaggle wake not confirmed: model=%s, %.1fs, %s", config.model_id, time.monotonic() - started, failure)
            async with self.lock:
                if not self.registered:
                    if isinstance(error, WakePushError) and error.rejected:
                        if error.paused:
                            self.fsm.data["manual_stop_hold"] = True
                        self.fail(failure)
                    else:
                        self.failure = failure

    async def healthy(self, upstream: Upstream, *, verify_stream=False) -> bool:
        stage = "model inventory"
        started = time.monotonic()
        try:
            async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=5) as client:
                headers = {"Authorization": "Bearer " + upstream.api_key}
                response = await client.get(upstream.base_url + "/models", headers=headers)
                if not response.is_success or not any(isinstance(item, dict) and item.get("id") == upstream.model
                                                       for item in response.json().get("data", [])):
                    return False
                stage = "worker health"
                health = await client.get(upstream.base_url.removesuffix("/v1") + "/health", headers=headers)
                if not health.is_success or not verify_stream:
                    return health.is_success
                stage = "authenticated inference"
                async with asyncio.timeout(VERIFY_INFERENCE_SEC), aclosing(upstream_completion(
                        client, upstream, [{"role": "user", "content": "Reply with OK."}], thought_tokens=0,
                        answer_tokens=16, temperature=0.2, read_timeout=VERIFY_INFERENCE_SEC)) as chunks:
                    answered = False
                    async for kind, delta in chunks:
                        answered |= kind == "content" and bool(delta.strip())
                    return answered
        except (httpx.HTTPError, ValueError, AttributeError, TypeError, TimeoutError, RuntimeError):
            return False
        finally:
            if verify_stream:
                logging.getLogger("uvicorn.error").info("GPU registration probe: %s, last stage %s, %.1fs", upstream.model, stage, time.monotonic()-started)

    async def claim(self, model_id: str, wake_token: str, worker_key: str) -> str:
        async with self.lock:
            reason = self.wakes.claim(model_id, wake_token, worker_key, wall_time())
            if not reason:
                self.failure = ""
                self.fsm.transition("WARMING_UP", model_id=model_id, now=wall_time())
            return reason

    async def register(self, url: str, model: str, *, wake_token: str | None = None, shared: str = "",
                       worker_key: str | None = None, bearer: str = "") -> tuple[str, int]:
        model_id = model if model in GPU_MODELS else MODEL_IDS.get(model)
        async with self.lock:
            if wake_token is not None:
                if shared or bearer:
                    return "", 403
            elif bearer:
                if (shared or not worker_key
                        or not hmac.compare_digest(worker_key.encode(), bearer.encode())):
                    return "", 403
            elif not self.config.verify(shared):
                return "", 403
            problem = self.wakes.check_registration(model_id, wake_token, bearer, wall_time())
            if problem and problem not in {"wake_in_progress", "worker_already_registered"}:
                LOGGER.info("GPU registration rejected: model=%s reason=%s", model_id or "unknown", problem)
                return "", 403
            key = self.config.secret if worker_key is None and wake_token is None and not bearer else worker_key
            if not key or not KEY.fullmatch(key) or not TUNNEL.fullmatch(url) or not model_id:
                return "", 422
            if wake_token is not None and hmac.compare_digest(wake_token, key):
                return "", 422
            upstream = Upstream(url + "/v1", GPU_MODELS[model_id]["name"], key, relay=True)
            if self.registered:
                return (self.registered.lease, 200) if self.registered.upstream == upstream else ("", 409)
            if problem:
                return "", 409
        if not await self.healthy(upstream, verify_stream=True):
            async with self.lock:
                self.failure = "Worker reached the router, but its authenticated model or inference check did not pass."
                return "", 503
        async with self.lock:
            lease = secrets.token_urlsafe(32)
            problem = self.wakes.register(model_id, wake_token, bearer, lease, key, wall_time())
            if problem:
                LOGGER.info("GPU registration rejected after probe: model=%s reason=%s", model_id, problem)
                return "", 409 if problem in {"wake_in_progress", "worker_already_registered"} else 403
            now = time.monotonic()
            self.registered = Registration(upstream, lease, now)
            self.last_inference = self.last_check = now
            self.failure = ""
            self.fsm.transition("LIVE", model_id=model_id, now=wall_time())
            return self.registered.lease, 200

    async def unregister(self, lease: str, *, bearer: str = "", shared: str = "") -> bool:
        async with self.lock:
            if self.wakes.unregister(lease, bearer, self.config.verify(shared), wall_time()):
                self.registered = None
                self.wakes.terminate(wall_time())
                self.fsm.transition("COOLDOWN", reason="GPU worker shut down", now=wall_time())
                return True
            return False

    def route_failed(self, upstream: Upstream) -> None:
        if self.route is upstream:
            self.fail("The GPU connection was lost. Fast CPU remains available when ready.")

    def fail(self, reason):
        self.registered = None
        self.failure = reason[:500]
        self.wakes.terminate(wall_time())
        self.fsm.transition("COOLDOWN", reason=self.failure, now=wall_time())
        LOGGER.warning("GPU released: %s", self.failure)

    async def stop_worker(self):
        async with self.lock:
            pushing = self.push_task if self.push_task and not self.push_task.done() else None
            if pushing:
                pushing.cancel()
            self.fsm.data["manual_stop_hold"] = True
            upstream = self.route
            self.wakes.terminate(wall_time(), cooldown=0)
            self.registered = None
            self.failure = ""
            self.fsm.transition("SLEEPING", reason="GPU paused manually - click Start GPU to resume", now=wall_time())
        if pushing:
            await asyncio.gather(pushing, return_exceptions=True)
        if upstream:
            task = asyncio.create_task(self.shutdown(upstream))
            self.shutdown_tasks.add(task)
            task.add_done_callback(self.shutdown_tasks.discard)

    async def shutdown(self, upstream):
        with suppress(httpx.HTTPError):
            async with httpx.AsyncClient(trust_env=False, timeout=3) as client:
                await client.post(upstream.base_url.removesuffix("/v1") + "/shutdown",
                                  headers={"Authorization": "Bearer " + upstream.api_key})

    async def heartbeat(self, bearer, payload):
        async with self.lock:
            credential = self.wakes.credential("", bearer, wall_time())
            if credential == "aborted":
                return {"stop": True}
            if credential != "valid" or not self.registered:
                return None
            self.fsm.data["last_heartbeat"] = wall_time()
            self.fsm.save()
            return {"stop": False}

    async def kaggle_status(self, *, quota=False):
        return await read_kaggle_status(self.config, quota=quota)

    async def monitor(self) -> None:
        reconciled = 0
        if self.config.token:
            with suppress(OSError, TimeoutError):
                await self.kaggle_status()
                await self.kaggle_status(quota=True)
        while True:
            await asyncio.sleep(1)
            now = time.monotonic()
            reason = self.fsm.tick(wall_time())
            if reason:
                async with self.lock:
                    self.fail(reason)
            if self.fsm.state in BUSY - {"LIVE"} and now - reconciled >= 15:
                reconciled = now
                try:
                    status = await self.kaggle_status()
                    async with self.lock:
                        reason = self.fsm.reconcile(status, now=wall_time())
                        if reason:
                            self.fail(reason)
                except (OSError, TimeoutError):
                    LOGGER.warning("Kaggle status temporarily unavailable")
            upstream = self.route
            if upstream and now - self.last_check >= 20:
                self.last_check = now
                if not await self.healthy(upstream):
                    self.route_failed(upstream)

    async def close(self) -> None:
        if self.push_task:
            self.push_task.cancel()
            await asyncio.gather(self.push_task, return_exceptions=True)
        if self.shutdown_tasks:
            await asyncio.gather(*self.shutdown_tasks, return_exceptions=True)
