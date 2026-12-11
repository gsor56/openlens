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
        return "png" if self.media_type == "image/png" else "jpg"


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


async def generate(client: httpx.AsyncClient, route: Upstream, text: str) -> Image:
    prompt = IMAGE_COMMAND.sub("", text, count=1).strip()
    if not prompt:
        raise ImageError("Describe the image you want to create.")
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
