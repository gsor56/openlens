"""Bounded Qwen thinking and grammar-constrained continuation over llama-server."""
from __future__ import annotations

from contextlib import aclosing
import json

import httpx

ASSISTANT = "<|im_start|>assistant\n"
THINK_OPEN = "<think>\n"
THINK_CLOSE = "\n</think>\n\n"
STOP = ["<|im_end|>", "<|endoftext|>"]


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
            if event.get("error"):
                raise RuntimeError("Model generation failed")
            if content := event.get("content"):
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
