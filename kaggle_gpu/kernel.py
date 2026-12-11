"""Private Kaggle script. Its upload contains public settings only; use Kaggle Secrets."""

import asyncio
from contextlib import nullcontext, suppress
import hashlib
import os
from pathlib import Path
import re
import shutil
import signal
import subprocess
import sys
import tarfile
import tempfile
import time
from urllib.parse import urlsplit

DEPLOYMENT = {}
MODEL = "Qwen3-30B-A3B-abliterated"
REPO = "mradermacher/Qwen3-30B-A3B-abliterated-GGUF"
REVISION = "5eed9fdfc8dd2a614fa0f344befbb68d9e049978"
GGUF = f"{MODEL}.Q4_K_M.gguf"
SIZE = 18_556_686_304
SHA256 = "60549f0232ed856dd0268e006e8f764620ea3eeaac3239ff0843e647dd9ae128"
LLAMA = "b13145"
ARTIFACTS = {
    f"llama-{LLAMA}-bin-ubuntu-cuda-12.8-x64.tar.gz": "d8149a5a607e21939e32588dc0cc02545858ed170956b4fb33463186ea0e4227",
    f"cudart-llama-{LLAMA}-bin-ubuntu-cuda-12.8-x64.tar.gz": "461e690267099f0057136b5a9f3791c89225e7129d642dd33d96f8b18f34184c",
}
CLOUDFLARED = "2026.11.1"
TUNNEL_SHA256 = "97bb3b02d23a5980fc9c15a1a270e692da1923f103f920d5b16d4931d5ab55e7"
TUNNEL_PATTERN = re.compile(rb"https://[a-z0-9-]+\.trycloudflare\.com\b")
IDLE_SEC = 900
THINK_BUDGET = 128
LOCAL = "http://127.0.0.1:8080"
RELAY = "http://127.0.0.1:8081"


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


def valid_file(path: Path) -> bool:
    try:
        with path.open("rb") as weights:
            return path.stat().st_size == SIZE and weights.read(4) == b"GGUF"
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
    if shutil.disk_usage(root).free < SIZE + 1_500_000_000:
        raise RuntimeError("Private mount missing and insufficient temporary disk for download.")
    install_deps(root, "huggingface_hub[hf_transfer]==0.30.2")
    os.environ.update(HF_HUB_ENABLE_HF_TRANSFER="1", HF_HUB_DISABLE_XET="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
    from huggingface_hub import hf_hub_download

    candidate = Path(hf_hub_download(REPO, GGUF, revision=REVISION, local_dir=root / "model"))
    with candidate.open("rb") as weights:
        if not valid_file(candidate) or hashlib.file_digest(weights, "sha256").hexdigest() != SHA256:
            raise RuntimeError("Fallback GGUF did not match the pinned artifact.")
    return candidate


def download(path: Path, url: str, expected: str) -> None:
    subprocess.run(["curl", "-fsSL", "--retry", "2", "--max-time", "180", "-o", str(path), url],
                   check=True, timeout=240)
    with path.open("rb") as data:
        if hashlib.file_digest(data, "sha256").hexdigest() != expected:
            raise RuntimeError("Runtime asset checksum mismatch.")


def binaries(root: Path) -> tuple[Path, Path, dict]:
    runtime = root / "runtime"
    runtime.mkdir()
    for filename, digest in ARTIFACTS.items():
        artifact = root / filename
        download(artifact, f"https://github.com/ggml-org/llama.cpp/releases/download/{LLAMA}/{filename}", digest)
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


async def serve(root: Path, router: str, dataset: str, secret: str) -> None:
    weights = model_path(root, dataset)
    server_bin, tunnel_bin, env = binaries(root)
    install_deps(root, "fastapi>=0.115,<1", "uvicorn>=0.32,<1", "httpx>=0.28,<1", "websockets>=15,<17")
    import httpx
    import uvicorn

    class RelayServer(uvicorn.Server):
        def capture_signals(self):
            return nullcontext()

    auth = {"X-GPU-Secret": secret}
    bearer = {"Authorization": "Bearer " + secret}
    keyfile = root / "llama.key"
    with os.fdopen(os.open(keyfile, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600), "w") as key:
        key.write(secret + "\n")
    llama = tunnel = relay_task = tunnel_log = None
    lease = ""
    activity = Activity()
    loop = asyncio.get_running_loop()
    owner = asyncio.current_task()
    loop.add_signal_handler(signal.SIGTERM, owner.cancel)
    async with httpx.AsyncClient(trust_env=False, follow_redirects=False, timeout=httpx.Timeout(180, connect=5)) as client:
        try:
            llama = await asyncio.create_subprocess_exec(str(server_bin), "-m", str(weights), "--alias", MODEL,
                "--host", "127.0.0.1", "--port", "8080", "--split-mode", "layer", "--tensor-split", "1,1",
                "-ngl", "99", "--ctx-size", "16384", "--parallel", "1", "--cache-prompt", "--flash-attn", "on",
                "--cache-type-k", "q8_0", "--cache-type-v", "q8_0",
                "--jinja", "--reasoning-format", "deepseek", "--reasoning-budget", str(THINK_BUDGET), "--api-key-file", str(keyfile),
                env=env, stdout=asyncio.subprocess.DEVNULL, stderr=asyncio.subprocess.STDOUT)
            async with asyncio.timeout(180):
                while True:
                    if llama.returncode is not None:
                        raise RuntimeError("CUDA llama-server exited before readiness.")
                    with suppress(httpx.HTTPError):
                        if (await client.get(LOCAL + "/health", headers=bearer, timeout=2)).is_success:
                            break
                    await asyncio.sleep(1)
            ready = await client.get(LOCAL + "/v1/models", headers=bearer, timeout=5)
            ready.raise_for_status()
            if not any(model.get("id") == MODEL for model in ready.json().get("data", [])):
                raise RuntimeError("CUDA llama-server did not advertise the expected model.")
            warm = await client.post(LOCAL + "/v1/chat/completions", headers=bearer, timeout=150, json={
                "model": MODEL, "messages": [{"role": "user", "content": "Reply with OK."}], "max_tokens": 32,
                "temperature": 0.2, "chat_template_kwargs": {"enable_thinking": False}, "stream": False})
            warm.raise_for_status()
            if not (warm.json()["choices"][0]["message"].get("content") or "").strip():
                raise RuntimeError("GPU warm-up returned no answer; not registering.")
            relay = RelayServer(uvicorn.Config(relay_app(client, secret, activity), host="127.0.0.1", port=8081,
                access_log=False, log_level="warning", timeout_graceful_shutdown=2,
                ws="websockets", ws_max_size=48_000, ws_max_queue=2, ws_per_message_deflate=False))
            relay_task = asyncio.create_task(relay.serve())
            async with asyncio.timeout(15):
                while not relay.started:
                    if relay_task.done():
                        raise RuntimeError("GPU relay failed to bind.")
                    await asyncio.sleep(0.1)
            tunnel = await asyncio.create_subprocess_exec(str(tunnel_bin), "tunnel", "--no-autoupdate",
                "--protocol", "http2", "--url", RELAY, env=env, stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.STDOUT)
            url = await asyncio.wait_for(tunnel_url(tunnel), 45)
            tunnel_log = asyncio.create_task(drain(tunnel))
            for _ in range(12):
                with suppress(httpx.HTTPError):
                    response = await client.post(router + "/api/gpu/register", json={"url": url, "model": MODEL},
                                                 headers=auth, timeout=15)
                    if response.is_success:
                        lease = response.json()["lease"]
                        break
                    if response.status_code in {400, 401, 403, 409, 422}:
                        raise RuntimeError(f"Router rejected GPU registration ({response.status_code}).")
                await asyncio.sleep(5)
            if not lease:
                raise RuntimeError("Could not register the healthy tunnel with Altare.")
            activity.last = time.monotonic()
            print("Registered the 30B GPU with OpenLens.", flush=True)
            last_router_contact = time.monotonic()
            while llama.returncode is None and tunnel.returncode is None and not relay_task.done():
                async with asyncio.timeout(10):
                    try:
                        response = await client.get(router + "/api/live/stats", timeout=5)
                        response.raise_for_status()
                        humans = response.json()["active_humans"]
                        if type(humans) is int and humans >= 0:
                            last_router_contact = time.monotonic()
                            if activity.expired(humans):
                                print("GPU idle for 15 minutes; shutting down.", flush=True)
                                break
                    except (httpx.HTTPError, KeyError, ValueError):
                        pass
                if time.monotonic() - last_router_contact > 120 and activity.expired(0):
                    break
                await asyncio.sleep(15)
        finally:
            if lease:
                with suppress(httpx.HTTPError):
                    await client.post(router + "/api/gpu/unregister", json={"lease": lease}, headers=auth, timeout=5)
            for task in (relay_task, tunnel_log):
                if task:
                    task.cancel()
            await asyncio.gather(*(stop(child) for child in (tunnel, llama)), return_exceptions=True)
            await asyncio.gather(*(task for task in (relay_task, tunnel_log) if task), return_exceptions=True)
            loop.remove_signal_handler(signal.SIGTERM)


def main() -> None:
    if not Path("/kaggle/working").is_dir():
        raise SystemExit("This kernel is for Kaggle, not a local machine.")
    router = os.environ.get("ALTARE_PUBLIC_URL", DEPLOYMENT.get("ALTARE_PUBLIC_URL", "")).rstrip("/")
    dataset = (os.environ.get("KAGGLE_MODEL_DATASET") or DEPLOYMENT.get("KAGGLE_MODEL_DATASET") or
               os.environ.get("KAGGLE_MODEL_KERNEL") or DEPLOYMENT.get("KAGGLE_MODEL_KERNEL", ""))
    parsed = urlsplit(router)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.username or parsed.password or parsed.port not in {None, 443}
            or parsed.path or parsed.query or parsed.fragment or not re.fullmatch(r"[a-zA-Z0-9_-]+/[a-zA-Z0-9_-]+", dataset)):
        raise SystemExit("Configure the HTTPS Altare origin and private Kaggle input slug before starting.")
    from kaggle_secrets import UserSecretsClient

    secret = UserSecretsClient().get_secret("GPU_SHARED_SECRET")
    if not re.fullmatch(r"[A-Za-z0-9_-]{32,128}", secret or ""):
        raise SystemExit("Configure a 32–128 character URL-safe GPU_SHARED_SECRET in Kaggle Secrets.")
    check_devices()
    with tempfile.TemporaryDirectory(prefix="openlens-gpu-", dir="/tmp") as directory:
        try:
            asyncio.run(serve(Path(directory), router, dataset, secret))
        except (KeyboardInterrupt, asyncio.CancelledError):
            pass
        except Exception as error:
            print(f"OpenLens GPU stopped: {type(error).__name__}", flush=True)
            raise SystemExit(1) from None


if __name__ == "__main__":
    main()
