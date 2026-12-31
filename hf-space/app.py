"""Isolated, opt-in remote inference for the grant demonstration."""
from __future__ import annotations

import asyncio
import hmac
import json
import os
import re
import time
from collections import deque
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, JSONResponse, StreamingResponse
from safety import AbuseGuard, DEVELOPER_SYSTEM_PROMPT, enforce_content

MODEL_ID = "Qwen/Qwen4-35B-A3B"
UPSTREAM = "http://127.0.0.1:8081"
PROCESS = None
STATE = "disabled"
FAILURE = "Model startup is opt-in; no model is configured."
GUARD = asyncio.Lock()
ACTIVE = 0
REQUEST_TIMES = deque()
STARTED = time.monotonic()
MANIFEST = json.loads(Path(__file__).with_name("model-manifest.json").read_text())
ABUSE_GUARD = AbuseGuard()


def make_client(**kwargs):
    return httpx.AsyncClient(trust_env=False, **kwargs)


def setting(name, default, minimum, maximum):
    return max(minimum, min(maximum, int(os.getenv(name, str(default)))))


def validate_payload(payload):
    if not isinstance(payload, dict):
        raise ValueError("Expected a JSON object.")
    messages = payload.get("messages")
    if not isinstance(messages, list) or not 1 <= len(messages) <= 24:
        raise ValueError("Provide between 1 and 24 text messages.")
    clean = []
    for message in messages:
        if not isinstance(message, dict) or message.get("role") not in {"system", "user", "assistant"}:
            raise ValueError("Unsupported message role.")
        if not isinstance(message.get("content"), str):
            raise ValueError("Only text messages are supported.")
        clean.append({"role": message["role"], "content": message["content"]})
    if sum(len(message["content"]) for message in clean) > setting("MAX_PROMPT_CHARS", 24000, 100, 24000):
        raise ValueError("Prompt exceeds the text limit.")
    tokens = payload.get("max_tokens", 1024)
    temperature = payload.get("temperature", 0.7)
    stream = payload.get("stream", True)
    if type(tokens) is not int or tokens < 1:
        raise ValueError("max_tokens must be a positive integer.")
    if type(temperature) not in {int, float} or not 0 <= temperature <= 2:
        raise ValueError("temperature must be between zero and two.")
    if type(stream) is not bool:
        raise ValueError("stream must be boolean.")
    enforce_content(clean)
    system = next((message for message in clean if message["role"] == "system"), None)
    if system is None:
        clean.insert(0, {"role": "system", "content": DEVELOPER_SYSTEM_PROMPT})
    else:
        system["content"] = system["content"] + "\n\n" + DEVELOPER_SYSTEM_PROMPT
    result = {"model": MODEL_ID, "messages": clean, "stream": stream,
              "max_tokens": min(tokens, setting("MAX_OUTPUT_TOKENS", 1024, 1, 4096)),
              "temperature": temperature}
    if stream:
        result["stream_options"] = {"include_usage": True}
    return result


async def acquire():
    global ACTIVE
    async with GUARD:
        now = time.monotonic()
        while REQUEST_TIMES and now - REQUEST_TIMES[0] >= 60:
            REQUEST_TIMES.popleft()
        if len(REQUEST_TIMES) >= setting("REQUESTS_PER_MINUTE", 10, 1, 60):
            raise HTTPException(429, "Demo rate limit reached.", headers={"Retry-After": "60"})
        if ACTIVE >= setting("MAX_CONCURRENCY", 1, 1, 4):
            raise HTTPException(429, "Demo inference slots are busy.", headers={"Retry-After": "5"})
        ACTIVE += 1
        REQUEST_TIMES.append(now)


async def release():
    global ACTIVE
    async with GUARD:
        ACTIVE = max(0, ACTIVE - 1)


def authorize(request):
    key = os.getenv("SPACE_API_KEY", "")
    if not key or not hmac.compare_digest(request.headers.get("authorization", "").encode(), ("Bearer " + key).encode()):
        raise HTTPException(401, "A server-side inference credential is required.")


async def stop_process():
    global PROCESS
    if PROCESS and PROCESS.returncode is None:
        PROCESS.terminate()
        try:
            await asyncio.wait_for(PROCESS.wait(), 10)
        except asyncio.TimeoutError:
            PROCESS.kill()
            await PROCESS.wait()


async def start_model():
    global PROCESS, STATE, FAILURE
    if os.getenv("START_INFERENCE", "0") != "1":
        return
    if not os.getenv("SPACE_ID") or os.getenv("SPACE_RUNTIME_CONFIRMED") != "1":
        STATE, FAILURE = "blocked", "Remote grant runtime is not confirmed; model loading is disabled."
        return
    repo = os.getenv("MODEL_REPO", "")
    revision = os.getenv("MODEL_REVISION", "")
    if (repo, revision) != (MANIFEST["repository"], MANIFEST["revision"]):
        STATE, FAILURE = "blocked", "The configured model does not match the official checkpoint manifest."
        return
    STATE, FAILURE = "blocked", "Official-checkpoint Gradio inference runtime is not implemented; no weights will be downloaded."


@asynccontextmanager
async def lifespan(_):
    startup = asyncio.create_task(start_model())
    try:
        yield
    finally:
        startup.cancel()
        await asyncio.gather(startup, return_exceptions=True)
        await stop_process()


app = FastAPI(title="OpenLens grant inference", docs_url=None, redoc_url=None, openapi_url=None, lifespan=lifespan)


@app.get("/")
async def home():
    return FileResponse(Path(__file__).with_name("index.html"))


@app.get("/health")
async def health():
    ready = STATE == "ready" and PROCESS is not None and PROCESS.returncode is None
    return JSONResponse({"state": STATE if ready or STATE != "ready" else "failed", "model_ready": ready,
                         "model_id": MODEL_ID, "uptime_seconds": round(time.monotonic() - STARTED, 2),
                         "active_requests": ACTIVE, "error": FAILURE or None}, status_code=200 if ready else 503)


async def stream_completion(payload):
    try:
        async with asyncio.timeout(setting("REQUEST_TIMEOUT_SECONDS", 180, 5, 600)):
            async with make_client(timeout=httpx.Timeout(60, connect=5)) as client:
                async with client.stream("POST", UPSTREAM + "/v1/chat/completions", json=payload) as response:
                    if response.status_code >= 400:
                        raise httpx.HTTPError("Inference failed")
                    finished = False
                    async for line in response.aiter_lines():
                        yield (line + "\n").encode()
                        if line.strip() == "data: [DONE]":
                            finished = True
                    if not finished:
                        raise httpx.HTTPError("Incomplete stream")
    except (httpx.HTTPError, TimeoutError):
        yield b'data: {"error":{"message":"Inference failed or timed out."}}\n\n'
        yield b"data: [DONE]\n\n"
    finally:
        await release()


async def check_context(payload):
    try:
        async with make_client(timeout=15) as client:
            template = await client.post(UPSTREAM + "/apply-template", json={"messages": payload["messages"]})
            template.raise_for_status()
            tokens = await client.post(UPSTREAM + "/tokenize", json={"content": template.json()["prompt"], "add_special": True})
            tokens.raise_for_status()
            count = len(tokens.json()["tokens"])
    except (httpx.HTTPError, KeyError, ValueError, TypeError):
        raise HTTPException(502, "Could not validate the prompt token budget.") from None
    if count + payload["max_tokens"] + 256 > setting("MODEL_CONTEXT", 16384, 2048, 1048576):
        raise HTTPException(413, "Prompt and output reservation exceed the per-slot context.")


@app.post("/v1/chat/completions")
async def chat(request: Request):
    authorize(request)
    session = request.headers.get("x-openlens-session", "")
    ip = request.client.host if request.client else "unknown"
    ABUSE_GUARD.consume(ABUSE_GUARD.identity(ip, session))
    raw = bytearray()
    try:
        async with asyncio.timeout(10):
            async for chunk in request.stream():
                if len(raw) + len(chunk) > 32768:
                    raise HTTPException(413, "Body exceeds 32 KiB.")
                raw.extend(chunk)
    except TimeoutError:
        raise HTTPException(408, "Request body timed out.") from None
    try:
        payload = validate_payload(json.loads(raw))
    except (TypeError, ValueError) as error:
        raise HTTPException(400, str(error)) from None
    if STATE != "ready" or PROCESS is None or PROCESS.returncode is not None:
        raise HTTPException(503, "Model is not ready; see /health.")
    await acquire()
    try:
        await check_context(payload)
    except BaseException:
        await release()
        raise
    if payload["stream"]:
        return StreamingResponse(stream_completion(payload), media_type="text/event-stream",
                                 headers={"Cache-Control": "no-store", "X-Accel-Buffering": "no"})
    try:
        async with asyncio.timeout(setting("REQUEST_TIMEOUT_SECONDS", 180, 5, 600)):
            async with make_client(timeout=60) as client:
                response = await client.post(UPSTREAM + "/v1/chat/completions", json=payload)
                response.raise_for_status()
                return JSONResponse(response.json(), headers={"Cache-Control": "no-store"})
    except (httpx.HTTPError, TimeoutError, ValueError):
        raise HTTPException(502, "Inference failed or timed out.") from None
    finally:
        await release()
