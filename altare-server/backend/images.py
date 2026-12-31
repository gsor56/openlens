"""Bounded image inference and short-lived, in-memory artifacts."""
from __future__ import annotations

import asyncio
import base64
from collections import OrderedDict
from dataclasses import dataclass
import json
import re
import secrets
import time

import httpx

from .inference import Upstream

MAX_IMAGE_BYTES = 2 * 1024 * 1024
MAX_RESPONSE_BYTES = 4 * ((MAX_IMAGE_BYTES + 2) // 3) + 65536
ARTIFACT_TTL = 300
MAKER_MODEL = "black-forest-labs/flux.2-klein-4b"
MAKER_ORIGIN = "https://black-forest-labs-flux-2-klein-4b.hf.space"
MAKER_CALL = MAKER_ORIGIN + "/gradio_api/call/infer"
MAKER_FILE = re.compile(re.escape(MAKER_ORIGIN) + r"/gradio_api/file=/tmp/gradio/[a-f0-9]{32,128}/[\w-]{1,128}\.webp", re.ASCII)
IMAGE_COMMAND = re.compile(r"^/image(?:\s+|$)", re.I)
IMAGE_REQUEST = re.compile(
    r"^(?:(?:can|could|would|will) you\s+)?(?:please\s+)?"
    r"(?:generate|create|make|paint|draw|render|design)\s+(?:me\s+)?(?:an?\s+|the\s+)?"
    r"(?:image|picture|photo(?:graph)?|illustration|painting|drawing|logo|poster|wallpaper)\b"
    r"(?!\s+(?:caption|description|filter|prompt|file|generator|processing|recognition|dataset|classification|editor|code)\b)",
    re.I,
)


def requested(text: str) -> bool:
    text = " ".join(text.split())
    return bool(IMAGE_COMMAND.match(text) or IMAGE_REQUEST.match(text))


class ImageError(RuntimeError):
    pass


@dataclass(frozen=True)
class Image:
    data: bytes
    media_type: str

    @property
    def extension(self):
        return {"image/png": "png", "image/jpeg": "jpg", "image/webp": "webp"}[self.media_type]


def decode_image(payload: bytes) -> Image:
    try:
        rows = json.loads(payload)["artifacts"]
        if not isinstance(rows, list) or len(rows) != 1 or not isinstance(rows[0], dict):
            raise ValueError
        if rows[0].get("finishReason") in {"CONTENT_FILTERED", "FILTERED"}:
            raise ImageError("The image model did not return a publishable image for this prompt.")
        if rows[0].get("finishReason") not in {"SUCCESS", "STOP"}:
            raise ValueError
        data = base64.b64decode(rows[0]["base64"], validate=True)
        if len(data) > MAX_IMAGE_BYTES:
            raise ValueError
        if data.startswith(b"\x89PNG\r\n\x1a\n") and data[12:16] == b"IHDR" and data[-8:-4] == b"IEND":
            return Image(data, "image/png")
        if data.startswith(b"\xff\xd8\xff") and data.endswith(b"\xff\xd9"):
            return Image(data, "image/jpeg")
    except (KeyError, TypeError, ValueError):
        pass
    raise ImageError("The image model did not return a supported image.")


async def read_limited(response: httpx.Response, maximum: int) -> bytes:
    response.raise_for_status()
    data = bytearray()
    async for chunk in response.aiter_bytes(8192):
        if len(data) + len(chunk) > maximum:
            raise ImageError("The image service exceeded the response size limit.")
        data.extend(chunk)
    return bytes(data)


async def maker_result(response: httpx.Response) -> str:
    response.raise_for_status()
    if response.headers.get("content-type", "").partition(";")[0] != "text/event-stream":
        raise ImageError("The image service did not return a progress stream.")
    pending = bytearray()
    event = b""
    total = 0
    async for chunk in response.aiter_bytes():
        total += len(chunk)
        if total > 65536:
            raise ImageError("The image service exceeded the progress size limit.")
        pending.extend(chunk)
        while (end := pending.find(b"\n")) >= 0:
            line = bytes(pending[:end]).rstrip(b"\r")
            del pending[:end + 1]
            if not line:
                event = b""
            elif line.startswith(b"event:"):
                event = line[6:].strip()
                if event == b"error":
                    raise ImageError("The image service declined the request or has no GPU capacity right now.")
            elif event == b"complete" and line.startswith(b"data:"):
                try:
                    result = json.loads(line[5:])[0]["url"]
                except (ValueError, KeyError, IndexError, TypeError):
                    break
                if isinstance(result, str) and MAKER_FILE.fullmatch(result):
                    return result
                raise ImageError("The image service did not return a trusted result file.")
    raise ImageError("The image service did not finish a new image.")


async def maker_image(client: httpx.AsyncClient, prompt: str) -> Image:
    payload = {"data": [prompt, [], "Distilled (4 steps)", secrets.randbelow(2**31), False, 512, 512, 4, 1.0, False]}
    async with asyncio.timeout(65):
        async with client.stream("POST", MAKER_CALL, json=payload, follow_redirects=False) as response:
            body = await read_limited(response, 4096)
        try:
            ticket = json.loads(body)["event_id"]
        except (ValueError, KeyError, TypeError):
            ticket = None
        if not isinstance(ticket, str) or not re.fullmatch(r"[a-f0-9]{32}", ticket):
            raise ImageError("The image service did not accept the request.")
        try:
            async with client.stream("GET", MAKER_CALL + "/" + ticket, follow_redirects=False) as response:
                url = await maker_result(response)
            async with client.stream("GET", url, follow_redirects=False) as response:
                response.raise_for_status()
                if response.headers.get("content-type", "").partition(";")[0] != "image/webp":
                    raise ImageError("The image service returned an unexpected file type.")
                data = await read_limited(response, MAX_IMAGE_BYTES)
        except httpx.HTTPStatusError:
            raise ImageError("The image job was accepted, but its result is unavailable. It was not submitted twice.") from None
    if (len(data) < 32 or data[:4] != b"RIFF" or int.from_bytes(data[4:8], "little") + 8 != len(data)
            or data[8:16] != b"WEBPVP8 " or data[23:26] != b"\x9d\x01\x2a"
            or data[26:30] != b"\x00\x02\x00\x02" or data[20] & 1
            or len(data) != 20 + ((int.from_bytes(data[16:20], "little") + 1) & ~1)):
        raise ImageError("The image service did not return the requested 512-pixel WebP.")
    return Image(data, "image/webp")


async def generate(client: httpx.AsyncClient, route: Upstream, text: str) -> Image:
    prompt = IMAGE_COMMAND.sub("", text, count=1).strip()
    if not prompt:
        raise ImageError("Describe the image you want to create.")
    if route.service == "maker_image":
        if route.model != MAKER_MODEL or route.base_url != MAKER_ORIGIN or route.api_key:
            raise ImageError("Unknown image service.")
        return await maker_image(client, prompt)
    headers = {"Authorization": "Bearer " + route.api_key, "Accept": "application/json"}
    body = bytearray()
    async with asyncio.timeout(45):
        async with client.stream("POST", route.base_url, headers=headers, json={"prompt": prompt}) as response:
            response.raise_for_status()
            if response.headers.get("content-type", "").split(";", 1)[0] != "application/json":
                raise ImageError("The image model did not return a supported image.")
            async for chunk in response.aiter_bytes(65536):
                if len(body) + len(chunk) > MAX_RESPONSE_BYTES:
                    raise ImageError("The image exceeds the size limit.")
                body.extend(chunk)
    return decode_image(body)


class ImageStore:
    def __init__(self, *, budget=8 * MAX_IMAGE_BYTES, clock=time.monotonic):
        self.items: OrderedDict[str, tuple[float, Image]] = OrderedDict()
        self.budget = budget
        self.size = 0
        self.clock = clock

    def prune(self):
        now = self.clock()
        while self.items and (self.size > self.budget or next(iter(self.items.values()))[0] <= now):
            _, (_, image) = self.items.popitem(last=False)
            self.size -= len(image.data)

    def put(self, image: Image) -> str:
        artifact = secrets.token_urlsafe(24)
        self.items[artifact] = (self.clock() + ARTIFACT_TTL, image)
        self.size += len(image.data)
        self.prune()
        return artifact

    def get(self, artifact: str) -> Image | None:
        self.prune()
        entry = self.items.get(artifact)
        return entry[1] if entry else None
