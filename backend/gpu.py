"""In-memory Kaggle wake, tunnel lease, and inference availability."""

from __future__ import annotations

import asyncio
from contextlib import suppress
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
from urllib.parse import urlsplit

import httpx

from .inference import Upstream, upstream_completion
from .gpu_catalog import GPU_MODELS, MODEL_IDS, QWEN3, QWEN4, ROOT, checked_id

GPU_MODEL = GPU_MODELS[QWEN3]["name"]
PAIRING_FILE = ROOT.parent / "runtime" / "secrets" / ".gpu-shared-secret"
SLUG = re.compile(r"[a-zA-Z0-9_-]{2,64}/[a-zA-Z0-9_-]{2,96}")
TUNNEL = re.compile(r"https://[a-z0-9][a-z0-9-]{1,62}\.trycloudflare\.com")
WAKE_COOLDOWN = 180
BOOT_DEADLINE = 1200
BOOT_ESTIMATE = 90
IDLE_TIMEOUT = 900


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

    def for_model(self, model_id: str):
        checked_id(model_id)
        dataset = self.qwen3_dataset if model_id == QWEN3 else self.qwen4_dataset
        return replace(self, model_id=model_id, dataset=dataset or (self.dataset if model_id == self.model_id else ""),
                       model_kernel=self.model_kernel if model_id == self.model_id else "")

    @classmethod
    def from_env(cls):
        secret = os.getenv("GPU_SHARED_SECRET", "")
        if not secret and os.name == "posix" and PAIRING_FILE.is_file() and not PAIRING_FILE.is_symlink():
            try:
                with os.fdopen(os.open(PAIRING_FILE, os.O_RDONLY | os.O_NOFOLLOW), encoding="ascii") as handle:
                    os.fchmod(handle.fileno(), 0o600)
                    secret = handle.read(130).strip()
            except (OSError, UnicodeError):
                secret = ""
        default = checked_id(os.getenv("DEFAULT_GPU_MODEL", QWEN4))
        return cls(secret, os.getenv("KAGGLE_API_TOKEN", ""),
                   os.getenv("KAGGLE_KERNEL_SLUG", ""), os.getenv("KAGGLE_MODEL_DATASET", ""),
                   os.getenv("ALTARE_PUBLIC_URL", "").rstrip("/"), os.getenv("KAGGLE_AUTO_WAKE", "1") == "1",
                   os.getenv("KAGGLE_MODEL_KERNEL", ""), checked_id(os.getenv("GPU_MODEL_ID", default)), default,
                   os.getenv("KAGGLE_QWEN3_DATASET", ""), os.getenv("KAGGLE_QWEN4_DATASET", ""))

    @property
    def can_register(self):
        return bool(re.fullmatch(r"[a-zA-Z0-9_-]{32,128}", self.secret))

    @property
    def can_wake(self):
        return bool(self.can_register and self.token and SLUG.fullmatch(self.kernel) and SLUG.fullmatch(self.dataset or self.model_kernel)
                    and https_origin(self.router))

    def verify(self, supplied: str):
        return self.can_register and hmac.compare_digest(supplied.encode(), self.secret.encode())


def stage_kernel(config: KaggleConfig, directory: Path) -> None:
    metadata = json.loads((ROOT / "kernel-metadata.json").read_text(encoding="utf-8"))
    datasets = list(dict.fromkeys(slug for slug in (config.dataset, config.qwen3_dataset, config.qwen4_dataset) if slug))
    if any(not SLUG.fullmatch(slug) for slug in datasets):
        raise ValueError("Invalid private GPU dataset slug.")
    metadata.update(id=config.kernel, dataset_sources=datasets,
                    kernel_sources=[config.model_kernel] if config.model_kernel and not config.dataset else [])
    source = (ROOT / "kernel.py").read_text(encoding="utf-8")
    public = {"ALTARE_PUBLIC_URL": config.router, "KAGGLE_MODEL_DATASET": config.dataset,
              "GPU_MODEL_ID": checked_id(config.model_id), "models": GPU_MODELS,
              "datasets": {key: config.for_model(key).dataset for key in GPU_MODELS}}
    if not config.dataset:
        public["KAGGLE_MODEL_KERNEL"] = config.model_kernel
    if source.count("DEPLOYMENT = {}") != 1:
        raise ValueError("Kernel deployment marker is missing or ambiguous.")
    (directory / "kernel.py").write_text(source.replace("DEPLOYMENT = {}", f"DEPLOYMENT = {public!r}", 1), encoding="utf-8")
    (directory / "kernel-metadata.json").write_text(json.dumps(metadata, indent=2) + "\n", encoding="utf-8")


async def push_kernel(config: KaggleConfig) -> None:
    executable = shutil.which("kaggle")
    if not executable:
        raise RuntimeError("Kaggle CLI is not installed on the router.")
    env = {key: os.environ[key] for key in ("PATH", "SYSTEMROOT", "SYSTEMDRIVE", "LD_LIBRARY_PATH", "LANG", "SSL_CERT_FILE")
           if key in os.environ}
    with tempfile.TemporaryDirectory(prefix="openlens-kaggle-") as temporary:
        directory = Path(temporary)
        await asyncio.to_thread(stage_kernel, config, directory)
        env.update(KAGGLE_API_TOKEN=config.token, KAGGLE_CONFIG_DIR=temporary, HOME=temporary)
        process = await asyncio.create_subprocess_exec(executable, "kernels", "push", "-p", temporary,
            env=env, stdin=asyncio.subprocess.DEVNULL, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.DEVNULL)
        try:
            if await asyncio.wait_for(process.wait(), 75):
                raise RuntimeError("Kaggle rejected the kernel push.")
        finally:
            if process.returncode is None:
                with suppress(ProcessLookupError):
                    process.kill()
                await process.wait()


@dataclass(frozen=True)
class Registration:
    upstream: Upstream
    lease: str = field(repr=False)
    started: float = field(default_factory=time.monotonic)


class GPU:
    def __init__(self, config: KaggleConfig):
        self.config = config
        self.lock = asyncio.Lock()
        self.registered: Registration | None = None
        self.waking_since: float | None = None
        self.target = config.default_model
        self.next_push = 0.0
        self.push_task: asyncio.Task | None = None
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
            presets[key] = {"state": state, "wake_available": can_wake and not active and not waiting, "context": spec["context"]}
        return {"state": "live" if self.registered else "waking" if waiting else "sleeping",
                "model": GPU_MODELS[target]["name"], "active_model": self.route.model if self.route else None,
                "model_id": target, "active_model_id": active, "default_model": self.config.default_model, "presets": presets,
                "devices": "2× T4" if self.registered else None, "wake_available": presets[target]["wake_available"],
                "boot_elapsed_sec": int(now - self.waking_since) if waiting else None,
                "boot_estimate_sec": BOOT_ESTIMATE,
                "uptime_sec": max(0, int(now - self.registered.started)) if self.registered else None,
                "idle_remaining_sec": max(0, min(IDLE_TIMEOUT, int(IDLE_TIMEOUT - (now - self.last_inference))))
                if self.registered and not humans and not self.inflight else None,
                "retry_after_sec": max(0, int(self.next_push - now + 0.999)), "notice": self.failure or None}

    async def wake(self, *, automatic=False, model_id=None) -> bool:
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
            self.push_task = asyncio.create_task(self.push(now, config))
            return True

    async def push(self, attempt: float, config: KaggleConfig) -> None:
        try:
            await push_kernel(config)
        except (OSError, RuntimeError, ValueError, TimeoutError):
            async with self.lock:
                if self.waking_since == attempt:
                    self.waking_since = None
                    self.failure = "Kaggle could not start. Check the private kernel, Dataset access and quota."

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
                async with asyncio.timeout(75):
                    answered = False
                    async for kind, delta in upstream_completion(client, upstream, [{"role":"user", "content":"Reply with OK."}],
                                                                 thought_tokens=0, answer_tokens=24, temperature=0.2):
                        answered |= kind == "content" and bool(delta.strip())
                    return answered
        except (httpx.HTTPError, ValueError, AttributeError, TypeError, TimeoutError, RuntimeError):
            return False
        finally:
            if verify_stream:
                logging.getLogger("uvicorn.error").info("GPU registration probe: %s, last stage %s, %.1fs", upstream.model, stage, time.monotonic()-started)

    async def register(self, url: str, model: str) -> tuple[str, int]:
        if not TUNNEL.fullmatch(url) or model not in MODEL_IDS:
            return "", 422
        upstream = Upstream(url + "/v1", model, self.config.secret, relay=True)
        async with self.lock:
            if self.registered:
                return (self.registered.lease, 200) if self.registered.upstream == upstream else ("", 409)
            if self.waking_since is not None and MODEL_IDS[model] != self.target:
                return "", 409
            if not await self.healthy(upstream, verify_stream=True):
                self.failure = "Worker reached the router, but its authenticated model or inference check did not pass."
                return "", 503
            now = time.monotonic()
            self.registered = Registration(upstream, secrets.token_urlsafe(32), now)
            self.waking_since = None
            self.last_inference = self.last_check = now
            self.failure = ""
            return self.registered.lease, 200

    async def unregister(self, lease: str) -> None:
        async with self.lock:
            if self.registered and hmac.compare_digest(lease.encode(), self.registered.lease.encode()):
                self.registered = None
                self.next_push = max(self.next_push, time.monotonic() + WAKE_COOLDOWN)

    def route_failed(self, upstream: Upstream) -> None:
        if self.route is upstream:
            self.registered = None
            self.next_push = max(self.next_push, time.monotonic() + WAKE_COOLDOWN)
            self.failure = "The GPU connection was lost. Fast CPU remains available when ready."

    async def monitor(self) -> None:
        while True:
            await asyncio.sleep(5)
            now = time.monotonic()
            if self.waking_since is not None and now - self.waking_since >= BOOT_DEADLINE:
                self.waking_since = None
                self.failure = "The Kaggle kernel did not register before the boot deadline."
            upstream = self.route
            if upstream and now - self.last_check >= 20:
                self.last_check = now
                if not await self.healthy(upstream):
                    self.route_failed(upstream)

    async def close(self) -> None:
        if self.push_task:
            self.push_task.cancel()
            await asyncio.gather(self.push_task, return_exceptions=True)
