"""Private Kaggle worker with per-launch registration and inference credentials."""

import asyncio
from collections import deque
from contextlib import nullcontext, suppress
import errno
import hashlib
import json
import math
import os
from pathlib import Path
import re
import secrets
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit
from urllib.request import Request, urlopen

DEPLOYMENT = {}
STAGED_WAKE = "WAKE_TOKEN" in DEPLOYMENT


def deployment_setting(name, default=""):
    if STAGED_WAKE:
        return DEPLOYMENT.get(name, default)
    return os.getenv(name, DEPLOYMENT.get(name, default))


MODELS = DEPLOYMENT.get("models") or json.loads(Path(__file__).with_name("models.json").read_text(encoding="utf-8"))
MODEL_ID = deployment_setting("GPU_MODEL_ID", "qwen3-30b-a3b")
if MODEL_ID not in MODELS:
    raise ValueError("Unknown GPU_MODEL_ID.")
SPEC = MODELS[MODEL_ID]
MODEL, GGUF = SPEC["name"], SPEC["filename"]
LLAMA = "b13171"
ARTIFACTS = {
    f"llama-{LLAMA}-bin-ubuntu-cuda-12.8-x64.tar.gz": "cf3216ad10c759152cefae78fd99ed06c3463a0fbe0ca90d03acf237cf666742",
    f"cudart-llama-{LLAMA}-bin-ubuntu-cuda-12.8-x64.tar.gz": "ae71fc04fd352174d58f64280ffec8fef0b082e78abab54cf32b711581878699",
}
CLOUDFLARED = "2026.11.1"
TUNNEL_SHA256 = "97bb3b02d23a5980fc9c15a1a270e692da1923f103f920d5b16d4931d5ab55e7"
TUNNEL_PATTERN = re.compile(rb"https://[a-z0-9-]+\.trycloudflare\.com\b")
IDLE_SEC = 900
THINK_BUDGET = 128
COLD_LOAD_SEC = 600
WARMUP_SEC = 180 if MODEL_ID == "qwen4-35b-a3b" else 90
SCRATCH_RESERVE = 2_000_000_000
QWEN4_SCRATCH_MIN = 35_000_000_000
LOCAL = "http://127.0.0.1:8080"
RELAY = "http://127.0.0.1:8081"
ROUTER_HEADERS = {"User-Agent": "OpenLens-Kaggle/1.0"}
DIAGNOSTIC_HEADERS = ("content-type", "server", "date", "cf-ray", "cf-mitigated", "x-openlens-gpu-router", "x-openlens-gpu-request-id")
TAIL_LOGS = deque(maxlen=12)


def log_router_response(label, response, *credentials):
    if response.is_success:
        print(f"{label} HTTP {response.status_code}.", flush=True)
        return

    def redact(value, limit):
        for credential in credentials:
            if credential:
                value = value.replace(credential, "[redacted]")
        return value[:limit] + (" [truncated]" if len(value) > limit else "")

    diagnostics = {name: redact(response.headers[name], 256) for name in DIAGNOSTIC_HEADERS if name in response.headers}
    if "x-openlens-gpu-router" in diagnostics:
        origin = "OpenLens router"
    elif "cf-mitigated" in diagnostics:
        origin = "Cloudflare mitigation"
    else:
        origin = "unmarked response (proxy or pre-update router)"
    body = redact(response.text, 2048)
    print(f"{label} HTTP {response.status_code} via {origin}; headers={json.dumps(diagnostics)}; body={json.dumps(body)}", flush=True)


def install_deps(root: Path, *packages: str) -> None:
    dest = root / "deps"
    subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(dest), *packages],
                   check=True, timeout=120)
    if str(dest) not in sys.path:
        sys.path.insert(0, str(dest))


def check_devices() -> None:
    result = subprocess.run(["nvidia-smi", "--query-gpu=name,memory.total", "--format=csv,noheader,nounits"],
                            check=True, capture_output=True, text=True, timeout=10)
    devices = [line.rsplit(",", 1) for line in result.stdout.splitlines() if line.strip()]
    if len(devices) != 2 or any(not name.strip().endswith(" T4") or int(memory) < 14_000 for name, memory in devices):
        raise RuntimeError("Two Tesla T4 devices are required; select GPU T4 ×2 on Kaggle.")


def valid_file(path: Path, spec=SPEC) -> bool:
    try:
        with path.open("rb") as weights:
            return path.stat().st_size == spec["size"] and weights.read(4) == b"GGUF"
    except OSError:
        return False


def model_path(root: Path, dataset: str, input_root: Path = Path("/kaggle/input")) -> Path:
    owner, slug = dataset.split("/", 1)
    for mount in (input_root / slug, input_root / "datasets" / owner / slug, input_root / "notebooks" / owner / slug,
                  input_root / owner / slug):
        for candidate in (mount / GGUF, mount / "model" / GGUF):
            if valid_file(candidate):
                print("Using the mounted private GGUF.", flush=True)
                return candidate
    return download_weights(root, SPEC)


def prefetch_weights(path: Path) -> int:
    buffer = bytearray(8 * 1024 * 1024)
    total = 0
    with path.open("rb", buffering=0) as weights:
        if hasattr(os, "posix_fadvise"):
            with suppress(OSError):
                os.posix_fadvise(weights.fileno(), 0, 0, os.POSIX_FADV_SEQUENTIAL)
        while count := weights.readinto(buffer):
            total += count
    return total


def stage_weights(root: Path, source: Path, model_id: str, spec: dict) -> tuple[Path, bool]:
    if source.is_relative_to(root):
        return source, True
    free = shutil.disk_usage(root).free
    required = max(spec["size"] + SCRATCH_RESERVE, QWEN4_SCRATCH_MIN if model_id == "qwen4-35b-a3b" else 0)
    print(f"Scratch disk free: {free:,} bytes; staging threshold: {required:,} bytes.", flush=True)
    started = time.monotonic()
    if free >= required:
        target = root / "model.gguf"
        print("Copying the mounted GGUF to local scratch.", flush=True)
        try:
            shutil.copyfile(source, target)
        except OSError as error:
            if error.errno not in {errno.ENOSPC, errno.EDQUOT}:
                raise
            target.unlink(missing_ok=True)
            print("Scratch copy ran out of space; falling back to sequential prefetch.", flush=True)
        else:
            if not valid_file(target, spec):
                raise RuntimeError("Local GGUF staging failed its size or magic check.")
            print(f"Local GGUF staged in {time.monotonic() - started:.1f}s.", flush=True)
            return target, True
    print("Prefetching the mounted GGUF sequentially; inference will use non-mapped eager loading.", flush=True)
    count = prefetch_weights(source)
    if count != spec["size"]:
        raise RuntimeError("The mounted GGUF did not provide the expected file size.")
    print(f"GGUF prefetch read {count:,} bytes in {time.monotonic() - started:.1f}s.", flush=True)
    return source, False


def download_weights(root: Path, spec: dict) -> Path:
    if shutil.disk_usage(root).free < spec["size"] + SCRATCH_RESERVE:
        raise RuntimeError("Insufficient disk for the selected GGUF and runtime reserve.")
    token = False
    if spec["gated"]:
        token = os.environ.get("HF_TOKEN")
        if not token:
            from kaggle_secrets import UserSecretsClient
            token = UserSecretsClient().get_secret("HF_TOKEN")
        if not token:
            raise RuntimeError("This model requires an authorized read-only HF_TOKEN in Kaggle Secrets.")
    install_deps(root, "huggingface_hub[hf_transfer]==0.30.2")
    os.environ.update(HF_HUB_ENABLE_HF_TRANSFER="1", HF_HUB_DISABLE_XET="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
    from huggingface_hub import hf_hub_download

    try:
        candidate = Path(hf_hub_download(spec["repo"], spec["filename"], revision=spec["revision"],
                                         local_dir=root / "model", token=token))
    except Exception:
        raise RuntimeError("GGUF download failed; check repository access, disk and network.") from None
    with candidate.open("rb") as weights:
        if not valid_file(candidate, spec) or hashlib.file_digest(weights, "sha256").hexdigest() != spec["sha256"]:
            raise RuntimeError("Fallback GGUF did not match the pinned artifact.")
    return candidate


def download(path: Path, url: str, expected: str) -> None:
    subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "180", "-o", str(path), url],
                   check=True, timeout=240)
    with path.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != expected:
            raise RuntimeError("Runtime asset checksum mismatch.")


def cuda_release(releases) -> tuple[str, dict]:
    candidates = []
    for release in releases:
        tag = release.get("tag_name", "")
        if release.get("draft") or not re.fullmatch(r"b[0-9]{5,7}", tag) or int(tag[1:]) < int(LLAMA[1:]):
            continue
        names = {name.replace(LLAMA, tag) for name in ARTIFACTS}
        assets = {asset["name"]: asset["digest"][7:] for asset in release.get("assets", [])
                  if asset.get("name") in names and re.fullmatch(r"sha256:[a-f0-9]{64}", asset.get("digest") or "")}
        if assets.keys() == names:
            candidates.append((int(tag[1:]), tag, assets))
    return max(candidates, key=lambda item: item[0])[1:] if candidates else (LLAMA, ARTIFACTS)


def latest_cuda() -> tuple[str, dict]:
    try:
        request = Request("https://api.github.com/repos/ggml-org/llama.cpp/releases?per_page=8", headers={"User-Agent": "OpenLens-worker"})
        with urlopen(request, timeout=8) as response:
            return cuda_release(json.loads(response.read(2_000_001)))
    except (OSError, ValueError, TypeError, AttributeError):
        return LLAMA, ARTIFACTS


def binaries(root: Path) -> tuple[Path, Path, dict]:
    runtime = root / "runtime"
    runtime.mkdir()
    release, artifacts = latest_cuda()
    print(f"CUDA runtime: {release}; model: {MODEL_ID}", flush=True)
    for filename, digest in artifacts.items():
        artifact = root / filename
        download(artifact, f"https://github.com/ggml-org/llama.cpp/releases/download/{release}/{filename}", digest)
        with tarfile.open(artifact) as archive:
            archive.extractall(runtime, filter="data")
        artifact.unlink()
    server = next(runtime.rglob("llama-server"))
    tunnel = root / "cloudflared"
    download(tunnel, f"https://github.com/cloudflare/cloudflared/releases/download/{CLOUDFLARED}/cloudflared-linux-amd64",
             TUNNEL_SHA256)
    tunnel.chmod(0o700)
    env = {key: os.environ[key] for key in ("PATH", "HOME", "CUDA_VISIBLE_DEVICES", "NVIDIA_VISIBLE_DEVICES",
                                           "LANG", "LD_LIBRARY_PATH") if key in os.environ}
    library_dirs = sorted({str(path.parent) for path in runtime.rglob("*.so*")})
    env["LD_LIBRARY_PATH"] = ":".join([*library_dirs, env.get("LD_LIBRARY_PATH", "")]).rstrip(":")
    return server, tunnel, env


class Activity:
    def __init__(self):
        self.last = time.monotonic()
        self.inflight = False
        self.stopping = False

    def expired(self, humans: int, now: float | None = None) -> bool:
        return humans == 0 and not self.inflight and (time.monotonic() if now is None else now) - self.last >= IDLE_SEC


def relay_app(client, secret: str, activity: Activity):
    import hmac
    import httpx
    from fastapi import FastAPI, Request, WebSocket, WebSocketDisconnect
    from starlette.responses import JSONResponse, Response

    relay = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def authorized(headers):
        return hmac.compare_digest(headers.get("authorization", "").encode(), ("Bearer " + secret).encode())

    headers = {"Authorization": "Bearer " + secret, "Accept-Encoding": "identity"}

    @relay.post("/shutdown")
    async def shutdown(request: Request):
        if not authorized(request.headers):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        activity.stopping = True
        return {"stop": True}

    @relay.get("/health")
    @relay.get("/v1/models")
    async def proxy(request: Request):
        if not authorized(request.headers):
            return JSONResponse({"error": "Unauthorized"}, status_code=401)
        try:
            response = await client.get(LOCAL + request.url.path, headers=headers, timeout=4)
            return Response(response.content, status_code=response.status_code, media_type="application/json")
        except httpx.HTTPError:
            return JSONResponse({"error": "Model unavailable"}, status_code=503)

    @relay.websocket("/inference")
    async def inference(socket: WebSocket):
        if not authorized(socket.headers) or socket.headers.get("origin"):
            await socket.close(code=1008)
            return
        await socket.accept()
        try:
            body = await asyncio.wait_for(socket.receive_json(), 5)
        except (TimeoutError, ValueError, WebSocketDisconnect, KeyError):
            with suppress(RuntimeError):
                await socket.close(code=1008)
            return
        if not isinstance(body, dict) or body.get("model") != MODEL or body.get("stream") is not True:
            await socket.close(code=1008)
            return
        if activity.inflight:
            await socket.send_json({"error": "The GPU slot is busy"})
            await socket.close()
            return
        activity.inflight = True
        activity.last = time.monotonic()

        async def forward():
            try:
                async with client.stream("POST", LOCAL + "/v1/chat/completions", json=body, headers=headers) as response:
                    response.raise_for_status()
                    async for line in response.aiter_lines():
                        if line.startswith("data:"):
                            await socket.send_text(line[5:].strip())
            except httpx.HTTPError:
                await socket.send_json({"error": "GPU model unavailable"})
            await socket.close()

        tasks = [asyncio.create_task(socket.receive()), asyncio.create_task(forward())]
        try:
            await asyncio.wait(tasks, return_when=asyncio.FIRST_COMPLETED)
        finally:
            for task in tasks:
                task.cancel()
            await asyncio.gather(*tasks, return_exceptions=True)
            activity.inflight = False
            activity.last = time.monotonic()

    return relay


async def stop(process) -> None:
    if process and process.returncode is None:
        with suppress(ProcessLookupError):
            process.terminate()
        try:
            await asyncio.wait_for(process.wait(), 4)
        except TimeoutError:
            with suppress(ProcessLookupError):
                process.kill()
            await process.wait()


async def tunnel_url(process) -> str:
    while line := await process.stdout.readline():
        if match := TUNNEL_PATTERN.search(line):
            return match[0].decode("ascii")
    raise RuntimeError("Cloudflare Quick Tunnel did not publish an address.")


async def drain(process) -> None:
    while await process.stdout.readline():
        pass


def model_flags(model_id: str, *, local_weights: bool = True, qwen4_t4_compat: bool = True) -> list[str]:
    qwen4 = model_id == "qwen4-35b-a3b"
    standard_attention = qwen4 and qwen4_t4_compat
    flags = ["-ngl", "99", "--tensor-split", "1,1", "-c", str(MODELS[model_id]["context"]),
             "--parallel", "1", "--no-warmup", "--jinja", "--cache-prompt", "--flash-attn", "off" if standard_attention else "auto",
             "-ctk", "q8_0", "-ctv", "f16" if standard_attention else "q8_0",
             "--load-mode", "mmap" if local_weights and not qwen4 else "none", "--lazy-mode", "off"]
    if qwen4:
        flags.extend(["-ot", "per_layer_token_embd=CPU", "--spec-type", "none",
                      "--temp", "1.0", "--top-p", "0.95", "--top-k", "20", "--min-p", "0.0", "--presence-penalty", "1.0"])
    return flags


def report_gpu_memory() -> None:
    try:
        sample = subprocess.run(["nvidia-smi", "--query-gpu=index,memory.used,memory.total", "--format=csv,noheader,nounits"],
                                check=True, capture_output=True, text=True, timeout=10)
        usage = [tuple(map(int, line.split(","))) for line in sample.stdout.splitlines() if line.strip()]
        if len(usage) != 2:
            raise ValueError("Expected two GPU memory samples.")
        print("GPU memory used/total: " + "; ".join(f"GPU {index}: {used}/{total} MiB" for index, used, total in usage), flush=True)
    except (OSError, subprocess.SubprocessError, ValueError):
        print("GPU memory sample unavailable.", flush=True)


def report_warmup(label: str, started: float, result: dict) -> None:
    rate = (result.get("timings") or {}).get("predicted_per_second")
    speed = f"{rate:.3f} tok/s" if isinstance(rate, (float, int)) and math.isfinite(rate) and rate > 0 else "unavailable"
    print(f"{label} passed in {time.monotonic() - started:.3f}s; timings.predicted_per_second={speed}.", flush=True)


async def probe_decode(client, headers: dict) -> None:
    started = time.monotonic()
    async with asyncio.timeout(60):
        response = await client.post(LOCAL + "/completion", headers=headers, timeout=60, json={
            "prompt": "OK", "n_predict": 1, "temperature": 0, "stream": False})
        response.raise_for_status()
        result = response.json()
        if (result.get("timings") or {}).get("predicted_n", 0) < 1:
            raise RuntimeError("Raw decode completed without generating a token.")
    report_warmup("Raw decode probe", started, result)


async def warm_up(client, headers: dict, model: str) -> None:
    started = time.monotonic()
    async with asyncio.timeout(WARMUP_SEC):
        response = await client.post(LOCAL + "/v1/chat/completions", headers=headers, timeout=WARMUP_SEC, json={
            "model": model, "messages": [{"role": "user", "content": "Reply OK"}], "max_tokens": 8,
            "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False}, "stream": False})
        response.raise_for_status()
        result = response.json()
        if not (result["choices"][0]["message"].get("content") or "").strip():
            raise RuntimeError("GPU warm-up returned no answer; not registering.")
    report_warmup("Local warm-up", started, result)


async def report_cuda_stages(process, boot_complete: asyncio.Event) -> None:
    stages = {b"ggml_cuda_init": "CUDA device initialization", b"llama_model_loader:": "reading GGUF metadata",
              b"load_tensors:": "loading tensors", b"offloaded": "layers offloaded", b"server is listening": "listening",
              b"out of memory": "device out of memory", b"invalid argument": "invalid runtime argument"}
    problems = re.compile(r"cuda(?: error|Error|Malloc)|out of memory|quantized V cache|invalid argument|"
                          r"(?:fail|error|unsupported).*?(?:mtp|draft|speculative|flash.attn|compute capability|load|buffer)|"
                          r"(?:mtp|draft|speculative|flash.attn).*?(?:fail|error|unsupported)|"
                          r"flash_attn\s*=|flash attention is|compute capability|failed to decode", re.I)
    tail, details = b"", 0
    while chunk := await process.stdout.read(4096):
        if boot_complete.is_set():
            continue
        text = tail + chunk
        for needle in tuple(stages):
            if needle in text.lower():
                print("CUDA stage: " + stages.pop(needle), flush=True)
        *lines, tail = text.split(b"\n")
        for row in lines:
            line = row.decode("utf-8", "replace").strip()
            TAIL_LOGS.append(re.sub(r"https?://\S+|/proc/\S+|[A-Za-z0-9_-]{32,}", "[redacted]", line)[:250])
            if details < 8 and problems.search(line):
                safe = re.sub(r"https?://\S+|/proc/\S+|[A-Za-z0-9_-]{32,}", "[redacted]", line)
                print("CUDA diagnostic: " + safe[:320], flush=True)
                details += 1
        tail = tail[-512:]


async def serve(root: Path, router: str, dataset: str, auth: dict, worker_key: str) -> None:
    install_deps(root, "fastapi>=0.115,<1", "uvicorn>=0.35,<1", "httpx>=0.28,<1", "websockets>=15,<17")
    import httpx
    import uvicorn

    class RelayServer(uvicorn.Server):
        def capture_signals(self):
            return nullcontext()

    bearer = {"Authorization": "Bearer " + worker_key}
    if "X-Wake-Token" in auth:
        async with httpx.AsyncClient(headers=ROUTER_HEADERS, trust_env=False, follow_redirects=False, timeout=20) as claim_client:
            response = await claim_client.post(router + "/api/gpu/claim", headers=auth,
                                                json={"model": MODEL_ID, "worker_api_key": worker_key})
            log_router_response("Boot claim", response, auth["X-Wake-Token"], worker_key)
            response.raise_for_status()
            if response.status_code != 204 and response.json().get("abort"):
                return
        auth = bearer
    weights, local_weights = stage_weights(root, model_path(root, dataset), MODEL_ID, SPEC)
    server_bin, tunnel_bin, env = binaries(root)
    qwen4_t4_compat = os.getenv("GPU_QWEN4_T4_COMPAT", "1") == "1"
    llama = tunnel = relay_task = tunnel_log = llama_log = None
    lease = ""
    activity = Activity()
    boot_complete = asyncio.Event()
    loop = asyncio.get_running_loop()
    owner = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, owner.cancel)
    flags = model_flags(MODEL_ID, local_weights=local_weights, qwen4_t4_compat=qwen4_t4_compat)
    async with httpx.AsyncClient(headers=ROUTER_HEADERS, trust_env=False, follow_redirects=False,
                                 timeout=httpx.Timeout(180, connect=5)) as client:
        stage = "CUDA cold load"
        started = time.monotonic()
        try:
            print(f"Loading {MODEL_ID} from {'local scratch' if local_weights else 'the private mount'} (deadline {COLD_LOAD_SEC}s).", flush=True)
            print(f"CUDA runtime flags: {' '.join(flags)}", flush=True)
            with os.fdopen(os.memfd_create("openlens-key"), "w+b") as keyfile:
                os.fchmod(keyfile.fileno(), 0o600)
                keyfile.write((worker_key + "\n").encode("ascii"))
                keyfile.seek(0)
                llama = await asyncio.create_subprocess_exec(str(server_bin), "-m", str(weights), "--alias", MODEL,
                    "--host", "127.0.0.1", "--port", "8080", "--split-mode", "layer", *flags,
                    "--reasoning-format", "deepseek", "--reasoning-budget", str(THINK_BUDGET),
                    "--api-key-file", f"/proc/self/fd/{keyfile.fileno()}", pass_fds=(keyfile.fileno(),),
                    env=env, stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
            llama_log = asyncio.create_task(report_cuda_stages(llama, boot_complete))
            next_report = started + 45
            async with asyncio.timeout(COLD_LOAD_SEC):
                while True:
                    if llama.returncode is not None:
                        print(f"CUDA process exited before readiness (code {llama.returncode}).", flush=True)
                        raise RuntimeError(f"CUDA llama-server exited before readiness (code {llama.returncode}).")
                    with suppress(httpx.HTTPError):
                        if (await client.get(LOCAL + "/health", headers=bearer, timeout=2)).is_success:
                            break
                    if time.monotonic() >= next_report:
                        print(f"CUDA load still running at {time.monotonic()-started:.0f}s.", flush=True)
                        next_report = time.monotonic() + 45
                    await asyncio.sleep(1)
            print(f"CUDA ready at {time.monotonic()-started:.1f}s; verifying model and warm-up.", flush=True)
            ready = await client.get(LOCAL + "/v1/models", headers=bearer, timeout=5)
            ready.raise_for_status()
            if not any(model.get("id") == MODEL for model in ready.json().get("data", [])):
                raise RuntimeError("CUDA llama-server did not advertise the expected model.")
            await asyncio.to_thread(report_gpu_memory)
            if MODEL_ID == "qwen4-35b-a3b":
                stage = "raw local decode"
                print("Starting raw one-token decode (no chat template).", flush=True)
                await probe_decode(client, bearer)
            stage = "local warm-up"
            await warm_up(client, bearer, MODEL)
            boot_complete.set()
            stage = "relay bind"
            relay = RelayServer(uvicorn.Config(relay_app(client, worker_key, activity), host="127.0.0.1", port=8081,
                access_log=False, log_level="warning", timeout_graceful_shutdown=2,
                ws="websockets-sansio", ws_max_size=48_000, ws_max_queue=2, ws_per_message_deflate=False))
            relay_task = asyncio.create_task(relay.serve())
            async with asyncio.timeout(15):
                while not relay.started:
                    if relay_task.done():
                        raise RuntimeError("GPU relay failed to bind.")
                    await asyncio.sleep(0.1)
            stage = "tunnel creation"
            tunnel = await asyncio.create_subprocess_exec(str(tunnel_bin), "tunnel", "--no-autoupdate",
                "--protocol", "http2", "--url", RELAY, env=env, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT)
            url = await asyncio.wait_for(tunnel_url(tunnel), 75)
            tunnel_log = asyncio.create_task(drain(tunnel))
            stage = "router registration"
            print("Tunnel created. Checking authenticated inference with the router.", flush=True)
            for _ in range(12):
                with suppress(httpx.HTTPError):
                    response = await client.post(router + "/api/gpu/register", json={"url": url, "model": MODEL_ID, "worker_api_key": worker_key},
                                                 headers=auth, timeout=100)
                    log_router_response("Registration", response, worker_key, auth.get("X-GPU-Secret"))
                    if response.is_success:
                        if response.json().get("abort"):
                            return
                        lease = response.json()["lease"]
                        break
                    if response.status_code in {400, 401, 403, 409, 422}:
                        raise RuntimeError(f"Router rejected GPU registration ({response.status_code}).")
                await asyncio.sleep(5)
            if not lease:
                raise RuntimeError("Could not register the healthy tunnel with Altare.")
            activity.last = time.monotonic()
            print(f"Registered {MODEL_ID} with OpenLens.", flush=True)
            stage = "serving"
            last_router_contact = time.monotonic()
            next_heartbeat = 0
            humans = 0
            while llama.returncode is None and tunnel.returncode is None and not relay_task.done():
                if activity.stopping:
                    break
                if time.monotonic() >= next_heartbeat:
                    next_heartbeat = time.monotonic() + 30
                    try:
                        memory = await asyncio.to_thread(subprocess.run, ["nvidia-smi", "--query-gpu=memory.used", "--format=csv,noheader,nounits"],
                                                         capture_output=True, text=True, timeout=5)
                        used = sum(int(row.strip()) for row in memory.stdout.splitlines() if row.strip().isdigit())
                        response = await client.post(router + "/api/gpu/heartbeat", headers=bearer, timeout=5,
                            json={"vram_used_mb": used, "idle_remaining_s": max(0, int(IDLE_SEC - (time.monotonic() - activity.last))),
                                  "active_requests": int(activity.inflight)})
                        if response.status_code == 403:
                            break
                        response.raise_for_status()
                        if response.json().get("stop"):
                            break
                        humans = response.json()["active_humans"]
                        if type(humans) is int and humans >= 0:
                            last_router_contact = time.monotonic()
                            if activity.expired(humans):
                                print("GPU idle for 15 minutes; shutting down.", flush=True)
                                break
                    except (httpx.HTTPError, KeyError, ValueError, subprocess.SubprocessError):
                        pass
                if activity.expired(humans) or time.monotonic() - last_router_contact > 90:
                    break
                await asyncio.sleep(1)
            if not activity.stopping and (llama.returncode is not None or tunnel.returncode is not None or relay_task.done()):
                raise RuntimeError("GPU llama-server, tunnel, or relay exited unexpectedly")
        except (TimeoutError, httpx.TimeoutException) as error:
            print(f"Timed out during {stage} after {time.monotonic()-started:.1f}s: {type(error).__name__}.", flush=True)
            with suppress(httpx.HTTPError):
                await client.post(router + "/api/gpu/failed", headers=auth, timeout=5,
                    json={"reason": f"Timed out during {stage}: {type(error).__name__}", "tail_logs": "\n".join(TAIL_LOGS)})
            raise
        except Exception as error:
            with suppress(httpx.HTTPError):
                await client.post(router + "/api/gpu/failed", headers=auth, timeout=5,
                    json={"reason": f"{stage}: {type(error).__name__}: {str(error)[:250]}", "tail_logs": "\n".join(TAIL_LOGS)})
            raise
        finally:
            if lease:
                with suppress(httpx.HTTPError):
                    await client.post(router + "/api/gpu/unregister", json={"lease": lease}, headers=bearer, timeout=5)
            for task in (relay_task, tunnel_log, llama_log):
                if task:
                    task.cancel()
            await asyncio.gather(*(stop(child) for child in (tunnel, llama)), return_exceptions=True)
            await asyncio.gather(*(task for task in (relay_task, tunnel_log, llama_log) if task), return_exceptions=True)
            loop.remove_signal_handler(signal.SIGTERM)


def registration_headers() -> dict:
    staged = DEPLOYMENT.pop("WAKE_TOKEN", None)
    supplied = os.environ.pop("WAKE_TOKEN", None)
    wake_token = staged if STAGED_WAKE else supplied
    if wake_token is not None:
        if not isinstance(wake_token, str) or not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", wake_token):
            raise SystemExit("Invalid staged wake credential.")
        return {"X-Wake-Token": wake_token}
    from kaggle_secrets import UserSecretsClient

    try:
        secret = UserSecretsClient().get_secret("GPU_SHARED_SECRET")
    except Exception:
        raise SystemExit("Manual runs require GPU_SHARED_SECRET; use an Altare wake for unattended startup.") from None
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", secret or ""):
        raise SystemExit("Invalid manual worker credential.")
    return {"X-GPU-Secret": secret}


def main() -> None:
    if not Path("/kaggle/working").is_dir():
        raise SystemExit("This kernel is for Kaggle, not a local machine.")
    router = deployment_setting("ALTARE_PUBLIC_URL").rstrip("/")
    staged_dataset = DEPLOYMENT.get("datasets", {}).get(MODEL_ID)
    dataset = ((staged_dataset if STAGED_WAKE else os.environ.get("KAGGLE_MODEL_DATASET") or staged_dataset)
               or deployment_setting("KAGGLE_MODEL_DATASET") or deployment_setting("KAGGLE_MODEL_KERNEL"))
    parsed = urlsplit(router)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in {None, 443}
            or parsed.path or parsed.query or parsed.fragment or not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+", dataset)):
        raise SystemExit("Configure the HTTPS Altare origin and private Kaggle input slug before starting.")
    auth = registration_headers()
    worker_key = secrets.token_urlsafe(32)
    try:
        check_devices()
        print(f"Verified two T4 GPUs; registration mode: {'one-time wake' if 'X-Wake-Token' in auth else 'manual'}.", flush=True)
        with tempfile.TemporaryDirectory(prefix="openlens-gpu-", dir="/tmp") as directory:
            asyncio.run(serve(Path(directory), router, dataset, auth, worker_key))
    except (KeyboardInterrupt, asyncio.CancelledError):
        pass
    except Exception as error:
        reason = f"{type(error).__name__}: {str(error)[:250]}"
        for credential in (*auth.values(), worker_key):
            reason = reason.replace(credential, "[redacted]")
        with suppress(Exception):
            request = Request(router + "/api/gpu/failed", data=json.dumps({"reason": reason, "tail_logs": "\n".join(TAIL_LOGS)}).encode(),
                              headers={**ROUTER_HEADERS, **auth, "Content-Type": "application/json"}, method="POST")
            with urlopen(request, timeout=5) as response:
                response.read(1024)
        print(f"OpenLens GPU stopped: {type(error).__name__}", flush=True)
        raise SystemExit(1) from None


if __name__ == "__main__":
    main()
