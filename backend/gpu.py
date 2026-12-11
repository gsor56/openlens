"""In-memory Kaggle wake, tunnel lease, and inference availability."""

from __future__ import annotations

import asyncio
from contextlib import aclosing, suppress
from dataclasses import dataclass, field, replace
import hashlib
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
from urllib.parse import urlsplit

import httpx

from .inference import Upstream, upstream_completion
from .gpu_catalog import GPU_MODELS, MODEL_IDS, QWEN3, QWEN4, ROOT, checked_id

GPU_MODEL = GPU_MODELS[QWEN3]["name"]
PAIRING_FILE = ROOT.parent / "runtime" / "secrets" / ".gpu-shared-secret"
WAKE_CONFIG_FILE = PAIRING_FILE.with_name(".kaggle-wake.json")
KEY = re.compile(r"[A-Za-z0-9_-]{32,128}")
SLUG = re.compile(r"[a-zA-Z0-9_-]{2,64}/[a-zA-Z0-9_-]{2,96}")
TUNNEL = re.compile(r"https://[a-z0-9][a-z0-9-]{1,62}\.trycloudflare\.com")
WAKE_COOLDOWN = 180
WAKE_TOKEN_TTL = 600
BOOT_DEADLINE = 1200
BOOT_ESTIMATE = 90
IDLE_TIMEOUT = 900
VERIFY_INFERENCE_SEC = 60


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
            process = await asyncio.create_subprocess_exec(executable, "kernels", "push", "-p", temporary, "--timeout", "7200",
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
    pass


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
        raise WakePushError("Kaggle did not accept the configured private datasets.")
    if not returncode and re.search(rb"(?m)^kernel version (?:\d+ )?successfully pushed\.", normalized):
        return
    if re.search(rb"\b(?:quota|resource exhausted|resource_exhausted)\b", normalized):
        raise WakePushError("Kaggle reported a quota or capacity limit.")
    if re.search(rb"\b(?:401|403)\s+client error\b|\b(?:unauthorized|permission denied|not authenticated)\b", normalized):
        raise WakePushError("Kaggle denied the kernel push. Check the router's account access.")
    raise WakePushError("Kaggle did not confirm the kernel push. Check the private kernel and Dataset access.")


@dataclass(frozen=True)
class Registration:
    upstream: Upstream
    lease: str = field(repr=False)
    started: float = field(default_factory=time.monotonic)


@dataclass
class WakeGrant:
    digest: bytes = field(repr=False)
    model_id: str
    expires_at: float
    used: bool = False
    claimed: tuple[bytes, float] | None = field(default=None, repr=False)

    @property
    def deadline(self) -> float:
        return self.claimed[1] if self.claimed else self.expires_at

    def accepts(self, token: str, model_id: str | None) -> bool:
        return bool(not self.used and self.model_id == model_id and time.monotonic() < self.expires_at
                    and KEY.fullmatch(token) and hmac.compare_digest(self.digest, hashlib.sha256(token.encode()).digest()))

    def accepts_worker(self, key: str, model_id: str | None) -> bool:
        return bool(self.claimed and self.model_id == model_id and time.monotonic() < self.deadline
                    and KEY.fullmatch(key) and hmac.compare_digest(self.claimed[0], hashlib.sha256(key.encode()).digest()))


class GPU:
    def __init__(self, config: KaggleConfig):
        self.config = config
        self.lock = asyncio.Lock()
        self.registered: Registration | None = None
        self.waking_since: float | None = None
        self.target = config.default_model
        self.next_push = 0.0
        self.push_task: asyncio.Task | None = None
        self.grant: WakeGrant | None = None
        self.failure = ""
        self.last_check = 0.0
        self.last_inference = 0.0
        self.inflight = 0

    @property
    def route(self) -> Upstream | None:
        return self.registered.upstream if self.registered else None

    def status(self, humans: int = 0, *, now: float | None = None) -> dict:
        now = time.monotonic() if now is None else now
        waiting = self.waking_since is not None
        active = MODEL_IDS[self.route.model] if self.route else None
        target = active or (self.target if waiting else self.config.default_model)
        presets = {}
        for key, spec in GPU_MODELS.items():
            can_wake = self.config.for_model(key).can_wake
            state = "live" if key == active else "waking" if waiting and key == target else "sleeping" if can_wake else "pending"
            presets[key] = {"state": state, "wake_available": can_wake and not active and not waiting and now >= self.next_push, "context": spec["context"]}
        return {"state": "live" if self.registered else "waking" if waiting else "sleeping",
                "model": GPU_MODELS[target]["name"], "active_model": self.route.model if self.route else None,
                "model_id": target, "active_model_id": active, "default_model": self.config.default_model, "presets": presets,
                "devices": "2× T4" if self.registered else None, "wake_available": presets[target]["wake_available"],
                "boot_elapsed_sec": int(now - self.waking_since) if waiting else None,
                "boot_estimate_sec": BOOT_ESTIMATE,
                "uptime_sec": max(0, int(now - self.registered.started)) if self.registered else None,
                "idle_remaining_sec": max(0, min(IDLE_TIMEOUT, int(IDLE_TIMEOUT - (now - self.last_inference))))
                if self.registered and not humans and not self.inflight else None,
                "retry_after_sec": max(0, int(self.next_push - now + 0.999)), "notice": self.failure or None,
                "automatic_wake": self.config.auto_wake and self.config.for_model(self.config.default_model).can_wake,
                "wake_token_ttl_sec": WAKE_TOKEN_TTL}

    async def wake(self, *, automatic=False, model_id=None) -> bool:
        if self.registered or self.waking_since is not None:
            return False
        config = self.config.for_model(model_id or self.config.default_model)
        async with self.lock:
            now = time.monotonic()
            if (not config.can_wake or (automatic and not config.auto_wake) or self.registered
                    or self.waking_since is not None or now < self.next_push or (self.push_task and not self.push_task.done())):
                return False
            self.next_push = now + WAKE_COOLDOWN
            self.waking_since = now
            self.failure = ""
            self.target = config.model_id
            wake_token = secrets.token_urlsafe(32)
            self.grant = WakeGrant(hashlib.sha256(wake_token.encode()).digest(), config.model_id, now + WAKE_TOKEN_TTL)
            self.push_task = asyncio.create_task(self.push(now, config, wake_token))
            return True

    async def push(self, attempt: float, config: KaggleConfig, wake_token: str) -> None:
        logger = logging.getLogger("uvicorn.error")
        try:
            await push_kernel(config, wake_token)
            logger.info("Kaggle push accepted: model=%s, %.1fs", config.model_id, time.monotonic() - attempt)
        except (OSError, RuntimeError, ValueError, httpx.HTTPError, TimeoutError) as error:
            failure = str(error) if isinstance(error, WakePushError) else "The router could not prepare the Kaggle wake."
            logger.warning("Kaggle wake failed: model=%s, %.1fs, %s", config.model_id, time.monotonic() - attempt, failure)
            async with self.lock:
                if self.waking_since == attempt:
                    self.waking_since = None
                    self.grant = None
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

    async def claim(self, model_id: str, wake_token: str, worker_key: str) -> bool:
        async with self.lock:
            grant = self.grant
            if (self.registered or self.waking_since is None or not grant or not KEY.fullmatch(worker_key)
                    or not grant.accepts(wake_token, model_id) or hmac.compare_digest(worker_key, wake_token)):
                return False
            grant.claimed = hashlib.sha256(worker_key.encode()).digest(), self.waking_since + BOOT_DEADLINE
            grant.used = True
            return True

    async def register(self, url: str, model: str, *, wake_token: str | None = None, shared: str = "",
                       worker_key: str | None = None, bearer: str = "") -> tuple[str, int]:
        model_id = model if model in GPU_MODELS else MODEL_IDS.get(model)
        async with self.lock:
            grant = self.grant if wake_token is not None or bearer else None
            if wake_token is not None:
                if shared or bearer or not grant or not grant.accepts(wake_token, model_id):
                    return "", 403
            elif bearer:
                if (shared or not grant or not worker_key or not grant.accepts_worker(bearer, model_id)
                        or not hmac.compare_digest(worker_key.encode(), bearer.encode())):
                    return "", 403
            elif not self.config.verify(shared):
                return "", 403
            key = self.config.secret if worker_key is None and wake_token is None and not bearer else worker_key
            if not key or not KEY.fullmatch(key) or not TUNNEL.fullmatch(url) or not model_id:
                return "", 422
            if wake_token is not None and hmac.compare_digest(wake_token, key):
                return "", 422
            upstream = Upstream(url + "/v1", GPU_MODELS[model_id]["name"], key, relay=True)
            if self.registered:
                return (self.registered.lease, 200) if self.registered.upstream == upstream else ("", 409)
            if self.waking_since is not None and model_id != self.target:
                return "", 409
            if not await self.healthy(upstream, verify_stream=True):
                self.failure = "Worker reached the router, but its authenticated model or inference check did not pass."
                return "", 503
            now = time.monotonic()
            if grant and (self.grant is not grant or now >= grant.deadline):
                return "", 403
            if self.grant:
                self.grant.used = True
                self.grant.claimed = None
            self.registered = Registration(upstream, secrets.token_urlsafe(32), now)
            self.waking_since = None
            self.last_inference = self.last_check = now
            self.failure = ""
            return self.registered.lease, 200

    async def unregister(self, lease: str, *, bearer: str = "", shared: str = "") -> bool:
        async with self.lock:
            if self.registered is None:
                return self.config.verify(shared)
            if (self.registered and hmac.compare_digest(lease.encode(), self.registered.lease.encode())
                    and ((bearer and hmac.compare_digest(bearer.encode(), self.registered.upstream.api_key.encode()))
                         or self.config.verify(shared))):
                self.registered = None
                self.next_push = max(self.next_push, time.monotonic() + WAKE_COOLDOWN)
                return True
            return False

    def route_failed(self, upstream: Upstream) -> None:
        if self.route is upstream:
            self.registered = None
            self.next_push = max(self.next_push, time.monotonic() + WAKE_COOLDOWN)
            self.failure = "The GPU connection was lost. Fast CPU remains available when ready."

    async def monitor(self) -> None:
        while True:
            await asyncio.sleep(5)
            now = time.monotonic()
            if self.waking_since is not None and self.grant and now >= self.grant.deadline:
                self.next_push = max(self.next_push, self.waking_since + BOOT_DEADLINE)
                self.waking_since = None
                self.failure = ("The claimed worker did not finish startup before the boot deadline." if self.grant.claimed
                                else "The one-time wake credential expired before verified registration.")
                self.grant = None
            upstream = self.route
            if upstream and now - self.last_check >= 20:
                self.last_check = now
                if not await self.healthy(upstream):
                    self.route_failed(upstream)

    async def close(self) -> None:
        self.grant = None
        if self.push_task:
            self.push_task.cancel()
            await asyncio.gather(self.push_task, return_exceptions=True)
