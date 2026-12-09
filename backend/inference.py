"""Options and incremental deltas for the pinned llama-server chat API."""
from __future__ import annotations

import json

import httpx


def sampling(thought_tokens: int, temperature: float) -> dict:
    return {
        "temperature": 0.6 if thought_tokens else temperature,
        "top_p": 0.95 if thought_tokens else 0.8,
        "top_k": 20, "min_p": 0, "repeat_penalty": 1.05,
        "chat_template_kwargs": {"enable_thinking": bool(thought_tokens)},
        "reasoning_format": "deepseek", "reasoning_budget_tokens": thought_tokens,
    }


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


async def completion(client: httpx.AsyncClient, base_url: str, body: dict, *, require_done: bool = False):
    parser = TaggedThought()
    finished = native = False
    async with client.stream("POST", f"{base_url}/v1/chat/completions", json={**body, "stream": True},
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
            if not (choices := event.get("choices")):
                continue
            choice = choices[0]
            finished |= bool(choice.get("finish_reason"))
            delta = choice.get("delta", {})
            if thought := delta.get("reasoning_content"):
                native = True
                yield "thinking", thought
            if token := delta.get("content"):
                for kind, piece in parser.feed(token):
                    if not (native and kind == "thinking"):
                        yield kind, piece
        for kind, piece in parser.feed("", final=True):
            if not (native and kind == "thinking"):
                yield kind, piece
    if require_done and not finished:
        raise RuntimeError("Model stream ended without completion")
