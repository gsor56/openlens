"""Bounded Qwen thinking and grammar-constrained continuation over llama-server."""
from __future__ import annotations

from contextlib import aclosing
from dataclasses import dataclass, field
import json
import os
from urllib.parse import urlsplit

import httpx

from .gpu_catalog import GPU_MODELS, QWEN4
from .telemetry import current

ASSISTANT = "<|im_start|>assistant\n"
THINK_OPEN = "<think>\n"
THINK_CLOSE = "\n</think>\n\n"
STOP = ["<|im_end|>", "<|endoftext|>"]
GPU_SERVER_THINK_BUDGET = 128


@dataclass(frozen=True)
class Upstream:
    base_url: str
    model: str
    api_key: str = field(repr=False, default="")
    relay: bool = False
    service: str = ""

    @classmethod
    def from_env(cls) -> Upstream | None:
        base = os.getenv("UPSTREAM_BASE_URL", "").strip().rstrip("/")
        model = os.getenv("UPSTREAM_MODEL", "").strip()
        key = os.getenv("UPSTREAM_API_KEY", "").strip()
        if not (base or model or key):
            return None
        url = urlsplit(base)
        secure = url.scheme == "https" or (url.scheme == "http" and url.hostname in {"127.0.0.1", "::1"})
        if not (secure and url.hostname and model) or url.username is not None or url.query or url.fragment:
            raise ValueError("Set UPSTREAM_BASE_URL to an HTTPS API base (HTTP only on loopback) and set UPSTREAM_MODEL.")
        return cls(base, model, key)


def sampling(thought_tokens: int, temperature: float) -> dict:
    return {
        "temperature": 0.6 if thought_tokens else temperature,
        "top_p": 0.95 if thought_tokens else 0.8,
        "top_k": 20, "min_p": 0, "repeat_penalty": 1.05, "presence_penalty": 1.15,
    }


def assistant_prefix(prompt: str) -> str:
    return prompt.rstrip("\n") + "\n" + ASSISTANT


class TaggedThought:
    def __init__(self):
        self.inside = False
        self.pending = ""

    def feed(self, text: str, *, final: bool = False):
        self.pending += text
        while self.pending:
            marker = "</think>" if self.inside else "<think>"
            kind = "thinking" if self.inside else "content"
            left, found, right = self.pending.partition(marker)
            if found:
                self.pending = right
                self.inside = not self.inside
                if left:
                    yield kind, left
                continue
            keep = 0 if final else max((size for size in range(1, len(marker))
                                       if left.endswith(marker[:size])), default=0)
            self.pending = left[-keep:] if keep else ""
            visible = left[:-keep] if keep else left
            if visible:
                yield kind, visible
            break


async def continuation(client: httpx.AsyncClient, base_url: str, prompt: str, output: int, options: dict, *,
                       stop: list[str], schema: dict | None = None):
    body = {**options, "prompt": prompt, "n_predict": output, "stop": stop, "stream": True, "cache_prompt": True}
    if schema is not None:
        body["json_schema"] = schema
    finished = False
    async with client.stream("POST", f"{base_url}/completion", json=body,
                             headers={"Accept": "text/event-stream", "Accept-Encoding": "identity"},
                             timeout=httpx.Timeout(300, connect=5)) as response:
        response.raise_for_status()
        async for line in response.aiter_lines():
            if not line.startswith("data:"):
                continue
            data = line[5:].strip()
            if data == "[DONE]":
                finished = True
                break
            event = json.loads(data)
            if current.get() is not None and (event.get("timings") or event.get("usage")):
                current.get().usage(event)
            if event.get("error"):
                raise RuntimeError("Model generation failed")
            if content := event.get("content"):
                if current.get() is not None:
                    current.get().observe(content)
                yield content
            if event.get("stop") is True:
                finished = True
                break
    if not finished:
        raise RuntimeError("Model stream ended without completion")


async def completion(client: httpx.AsyncClient, base_url: str, prompt: str, *, thought_tokens: int,
                     answer_tokens: int, temperature: float, schema: dict | None = None):
    options = sampling(thought_tokens, temperature)
    opening = prompt + THINK_OPEN
    reason = []
    if thought_tokens:
        async with aclosing(continuation(client, base_url, opening, thought_tokens,
                                        options, stop=["</think>", *STOP])) as chunks:
            async for delta in chunks:
                reason.append(delta)
                yield "thinking", delta
    continuation_prompt = opening + "".join(reason).rstrip() + THINK_CLOSE
    parser = TaggedThought()
    async with aclosing(continuation(client, base_url, continuation_prompt, answer_tokens,
                                     options, stop=STOP, schema=schema)) as chunks:
        async for token in chunks:
            for kind, delta in parser.feed(token):
                if kind == "content":
                    yield kind, delta
    for kind, delta in parser.feed("", final=True):
        if kind == "content":
            yield kind, delta


async def relay_frames(upstream: Upstream, body: dict, headers: dict):
    from websockets.asyncio.client import connect
    from websockets.exceptions import WebSocketException

    class DirectSocket(connect):
        def process_redirect(self, exc):
            return exc

    url = "wss://" + upstream.base_url.removeprefix("https://").removesuffix("/v1") + "/inference"
    try:
        async with DirectSocket(url, additional_headers=headers, proxy=None, compression=None, open_timeout=6,
                                close_timeout=1, max_size=65_536, max_queue=8) as socket:
            await socket.send(json.dumps(body, ensure_ascii=False, separators=(",", ":")))
            async for frame in socket:
                yield frame
    except (OSError, TimeoutError, WebSocketException):
        raise httpx.RequestError("GPU relay is unavailable") from None


async def upstream_frames(client: httpx.AsyncClient, upstream: Upstream, body: dict, headers: dict, *, read_timeout: float):
    if upstream.relay:
        async with aclosing(relay_frames(upstream, body, {"Authorization": headers["Authorization"]})) as frames:
            async for frame in frames:
                yield frame
        return
    for _ in range(2):
        async with client.stream("POST", f"{upstream.base_url}/chat/completions", json=body, headers=headers,
                                 follow_redirects=False, timeout=httpx.Timeout(read_timeout, connect=5)) as response:
            if response.status_code in {400, 422} and body.pop("response_format", None) is not None:
                continue
            response.raise_for_status()
            async for line in response.aiter_lines():
                if line.startswith("data:"):
                    yield line[5:].strip()
        break


@dataclass
class Finish:
    reason: str = ""
    tool_requested: bool = False
    declined: bool = False


class TruncatedStream(RuntimeError):
    pass


async def upstream_completion(client: httpx.AsyncClient, upstream: Upstream, messages: list[dict], *,
                              thought_tokens: int, answer_tokens: int, temperature: float, schema: dict | None = None,
                              outcome: Finish | None = None, read_timeout: float | None = None):
    options = sampling(thought_tokens, temperature)
    headers = {"Accept": "text/event-stream", "Accept-Encoding": "identity"}
    if upstream.api_key:
        headers["Authorization"] = f"Bearer {upstream.api_key}"
    hosted = upstream.service == "nvidia"
    visible_thought = bool(thought_tokens) or hosted
    budget = thought_tokens + answer_tokens
    body = {"model": upstream.model, "messages": messages, "stream": True,
            "max_tokens": max(256, budget) if hosted else budget}
    if not hosted:
        body.update(temperature=options["temperature"], top_p=options["top_p"])
    if hosted and upstream.model == "moonshotai/kimi-k3.1-pro":
        body["chat_template_kwargs"] = {"enable_thinking": bool(thought_tokens) and schema is None}
    if upstream.relay:
        if upstream.model == GPU_MODELS[QWEN4]["name"] and thought_tokens:
            options.update(temperature=1.0, top_p=0.95, top_k=20, min_p=0.0, presence_penalty=1.0)
        body.update(options, chat_template_kwargs={"enable_thinking": bool(thought_tokens)},
                    max_tokens=(GPU_SERVER_THINK_BUDGET if thought_tokens else 0) + answer_tokens, cache_prompt=True)
    if schema is not None:
        latest = dict(messages[-1])
        schema_text = "\nReturn exactly one JSON object, with no code fence or other text: " + json.dumps(schema, separators=(",", ":"))
        if isinstance(latest["content"], list):
            latest["content"] = [*latest["content"], {"type": "text", "text": schema_text}]
        else:
            latest["content"] += schema_text
        body["messages"] = [*messages[:-1], latest]
        if not hosted:
            body["response_format"] = ({"type": "json_object", "schema": schema} if upstream.relay
                                       else {"type": "json_object"})
    parser = TaggedThought()
    result = outcome if outcome is not None else Finish()
    body["stream_options"] = {"include_usage": True}
    finished = False
    usage_event = None
    async with aclosing(upstream_frames(client, upstream, body, headers, read_timeout=read_timeout or (65 if hosted else 300))) as frames:
        async for data in frames:
            if data == "[DONE]":
                finished = True
                result.reason = result.reason or "done"
                break
            event = json.loads(data)
            if current.get() is not None and (event.get("timings") or event.get("usage")):
                usage_event = event
            if event.get("error"):
                raise RuntimeError("Upstream generation failed")
            choices = event.get("choices") or []
            if not choices:
                continue
            choice = choices[0]
            delta = choice.get("delta") or {}
            if current.get() is not None and any(isinstance(delta.get(key), str) and delta[key] for key in ("content", "reasoning_content", "reasoning")):
                current.get().observe((delta.get("reasoning_content") or delta.get("reasoning") or "") + (delta.get("content") or ""))
            result.tool_requested |= bool(delta.get("tool_calls") or delta.get("function_call"))
            result.declined |= bool(delta.get("refusal"))
            reasoning = delta.get("reasoning_content") or delta.get("reasoning")
            if visible_thought and isinstance(reasoning, str) and reasoning:
                yield "thinking", reasoning
            text = delta.get("content")
            if isinstance(text, str) and text:
                for kind, part in parser.feed(text):
                    if kind == "content" or visible_thought:
                        yield kind, part
            reason = choice.get("finish_reason")
            if isinstance(reason, str) and reason.strip():
                result.reason = reason if reason in {"stop", "length", "tool_calls", "function_call", "content_filter", "eos", "end_turn"} else "other"
                result.tool_requested |= result.reason in {"tool_calls", "function_call"}
                result.declined |= result.reason == "content_filter"
                finished = True
                continue
    if not finished:
        raise TruncatedStream("Upstream stream ended without completion")
    if current.get() is not None and usage_event is not None:
        current.get().usage(usage_event)
    for kind, part in parser.feed("", final=True):
        if kind == "content" or visible_thought:
            yield kind, part
