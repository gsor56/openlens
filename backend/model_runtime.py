"""Single-slot model lifecycle owned by the API process."""
from __future__ import annotations

import asyncio
import contextlib
import os
from pathlib import Path
import subprocess
import sys
import time

import httpx

from .model_catalog import CATALOG, DEFAULT_MODEL, ROOT, ModelSpec, installed

LOAD_TIMEOUT = 75.0
MEMORY_TARGET = 4_000_000_000


def drop_model_cache(model: ModelSpec) -> None:
    if hasattr(os, "posix_fadvise"):
        with contextlib.suppress(OSError), model.path.open("rb") as weights:
            os.posix_fadvise(weights.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)


def over_memory_target() -> bool:
    cgroup = Path("/sys/fs/cgroup")
    try:
        hard_limit = int((cgroup / "memory.max").read_text())
        current = int((cgroup / "memory.current").read_text())
    except (OSError, ValueError):
        return False
    return current >= min(MEMORY_TARGET, hard_limit)


class ModelRuntime:
    def __init__(self, base_url: str, *, managed: bool = False, root: Path = ROOT):
        self.base_url = base_url
        self.managed = managed
        self.root = root
        self.model = CATALOG.get(os.getenv("OPENLENS_MODEL_PROFILE", "fast"), DEFAULT_MODEL)
        self.target: ModelSpec | None = None
        self.error = ""
        self.serving = False
        self.process: subprocess.Popen | None = None
        self.transition: asyncio.Task | None = None
        self.watchdog: asyncio.Task | None = None
        self.retry_after = 0.0

    @property
    def ready(self) -> bool:
        return not self.managed or (self.serving and self.target is None and self.process is not None
                                    and self.process.poll() is None)

    def start(self) -> None:
        if self.managed:
            self.schedule(self.model)
            self.watchdog = asyncio.create_task(self.watch())

    def schedule(self, model: ModelSpec) -> None:
        if self.target is not None:
            raise RuntimeError("A model transition is already running")
        self.target = model
        self.error = ""
        self.transition = asyncio.create_task(self.replace(model))

    def spawn(self, model: ModelSpec) -> subprocess.Popen:
        if not installed(model):
            raise RuntimeError("GGUF is unavailable or not verified")
        logs = self.root / "runtime" / "logs"
        logs.mkdir(parents=True, exist_ok=True)
        threads = "1" if os.getenv("MODEL_THREADS") == "1" else "2"
        batch_threads = "1" if os.getenv("MODEL_BATCH_THREADS", threads) == "1" else "2"
        command = [
            sys.executable, "backend/cpu_limit.py", "--percent", os.getenv("MODEL_CPU_PERCENT", "105"),
            "--parent-pid", str(os.getpid()), "--lock-file", "runtime/llama.lock", "--",
            "llama.cpp/build/bin/llama-server", "-m", str(model.path), "--alias", model.key,
            "--host", "127.0.0.1", "--port", "8080", "-t", threads, "-tb", batch_threads, "-c", "4096",
            "--parallel", "1", "-b", "16", "-ub", "16", "--cache-type-k", "q8_0", "--cache-type-v", "q8_0",
            "--cache-prompt", "-fa", "on", "--load-mode", "dio" if model.thinking_only else "none", "--jinja", "--reasoning-format", "deepseek",
            "--reasoning-budget", "224",
        ]
        with (logs / "llama.log").open("ab", buffering=0) as log:
            log.write(f"\n[OpenLens] launching preset {model.key}\n".encode("ascii"))
            return subprocess.Popen(command, cwd=self.root, stdin=subprocess.DEVNULL, stdout=log, stderr=log)

    async def stop(self) -> None:
        self.serving = False
        process = self.process
        if process is None:
            return
        if process.poll() is None:
            with contextlib.suppress(ProcessLookupError):
                process.terminate()
            await asyncio.to_thread(process.wait, timeout=14)
        self.process = None

    async def load(self, model: ModelSpec) -> None:
        if self.process is not None:
            raise RuntimeError("Previous process must exit before loading another GGUF")
        for candidate in CATALOG.values():
            await asyncio.to_thread(drop_model_cache, candidate)
        self.process = self.spawn(model)
        async with asyncio.timeout(LOAD_TIMEOUT), httpx.AsyncClient(trust_env=False, timeout=2) as client:
            while self.process.poll() is None:
                if model.thinking_only:
                    await asyncio.to_thread(drop_model_cache, model)
                if over_memory_target():
                    raise RuntimeError("Selected model exceeded the container memory target")
                try:
                    health = await client.get(f"{self.base_url}/health")
                    if health.is_success:
                        served = await client.get(f"{self.base_url}/v1/models")
                        if served.is_success and any(item.get("id") == model.key for item in served.json().get("data", [])):
                            await asyncio.to_thread(drop_model_cache, model)
                            if over_memory_target():
                                raise RuntimeError("Selected model exceeded the container memory target")
                            self.model = model
                            self.serving = True
                            return
                except (httpx.HTTPError, ValueError):
                    pass
                await asyncio.sleep(0.5)
        raise RuntimeError("llama-server exited before the selected model was ready")

    async def replace(self, model: ModelSpec) -> None:
        previous = self.model if self.serving else None
        try:
            await self.stop()
            await self.load(model)
        except (OSError, RuntimeError, TimeoutError, subprocess.SubprocessError):
            self.error = f"Could not start {model.label}."
            with contextlib.suppress(OSError, RuntimeError, TimeoutError, subprocess.SubprocessError):
                await self.stop()
                if previous is not None and previous != model:
                    await self.load(previous)
                    self.error += " The previous model is available."
            self.retry_after = time.monotonic() + 30
        finally:
            self.target = None

    async def watch(self) -> None:
        while True:
            await asyncio.sleep(2)
            if self.target is None and not self.ready and time.monotonic() >= self.retry_after and installed(self.model):
                self.retry_after = time.monotonic() + 30
                self.schedule(self.model)

    async def close(self) -> None:
        for task in (self.watchdog, self.transition):
            if task is not None:
                task.cancel()
                await asyncio.gather(task, return_exceptions=True)
        await self.stop()
