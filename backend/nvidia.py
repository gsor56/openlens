"""Allowlisted NVIDIA Build models and bounded access to the hosted trial."""
from __future__ import annotations

from collections import deque
import json
import os
from pathlib import Path
import re
import time

from .inference import Upstream

BASE_URL = "https://integrate.api.nvidia.com/v1"
IMAGE_BASE = "https://ai.api.nvidia.com/v1/genai"
IMAGE_MODELS = {"black-forest-labs/flux.2-klein-4b", "black-forest-labs/flux-3-image-klein"}
FAST_ROUTES = ("nvidia/nemotron-3.5-bolt-e4b", "poolside/laguna-xs-2.1", "minimaxai/minimax-m3.1-flash",
               "nvidia/nemotron-3.5-super-vl-120b-a12b", "thinkingmachines/inkling-2-mini")
PREFIX = "nvidia:"
ROUTABLE = {"working", "intermittent"}
CATALOG = Path(__file__).with_name("nvidia_models.json")
KEY_PATH = CATALOG.parents[1] / "runtime" / "secrets" / ".nvidia-api-key"
MODEL_ID = re.compile(r"[a-z0-9_.-]+/[a-z0-9_.-]+")


def read_key() -> str:
    key = os.getenv("NVIDIA_API_KEY", "").strip()
    if not key:
        try:
            if KEY_PATH.is_symlink() or not KEY_PATH.is_file():
                return ""
            if os.name == "posix":
                KEY_PATH.chmod(0o600)
            with KEY_PATH.open(encoding="ascii") as secret:
                key = secret.read(513).strip()
        except (OSError, UnicodeError):
            return ""
    return key if re.fullmatch(r"nvapi-[a-zA-Z0-9_-]{16,500}", key) else ""


def limit(name: str, default: int, bound: int) -> int:
    try:
        return max(1, min(bound, int(os.getenv(name, default))))
    except ValueError:
        return default


def load_catalog() -> dict:
    try:
        catalog = json.loads(CATALOG.read_text(encoding="utf-8"))
        rows = catalog["models"]
        if len(rows) > 120 or len({row["id"] for row in rows}) != len(rows):
            raise ValueError("Invalid NVIDIA catalog size or duplicate id")
        for row in rows:
            if (not MODEL_ID.fullmatch(row["id"]) or not row["name"] or not row["kind"] or not row["note"]
                    or row["status"] not in ROUTABLE | {"deprecated", "unavailable", "unverified", "specialized", "api_only"}
                    or (row.get("capability") == "image" and row["id"] not in IMAGE_MODELS)):
                raise ValueError("Invalid NVIDIA catalog record")
        return catalog
    except (OSError, ValueError, TypeError, KeyError):
        return {"checked_on": None, "models": []}


class NvidiaError(RuntimeError):
    def __init__(self, status_code: int, message: str):
        super().__init__(message)
        self.status_code = status_code


class NvidiaModels:
    def __init__(self, *, key: str | None = None, catalog: dict | None = None, clock=time.monotonic):
        catalog = load_catalog() if catalog is None else catalog
        self.checked_on = catalog["checked_on"]
        self.models = {row["id"]: row for row in catalog["models"]}
        self._key = read_key() if key is None else key
        self.clock = clock
        self.per_minute = limit("NVIDIA_REQUESTS_PER_MINUTE", 12, 30)
        self.per_day = limit("NVIDIA_REQUESTS_PER_DAY", 250, 1000)
        self.minute: deque[float] = deque()
        self.day: deque[float] = deque()
        self.override: dict[str, tuple[float, str, str]] = {}
        self.provider_override: tuple[float, str, str] | None = None

    @property
    def configured(self) -> bool:
        return bool(self._key)

    def state(self, row: dict, now: float) -> tuple[str, str]:
        if row["status"] not in ROUTABLE:
            return row["status"], row["note"]
        if not self.configured:
            return "setup", "Hosted inference is not configured on this router."
        for state in (self.override.get(row["id"]), self.provider_override):
            if state and now < state[0]:
                return state[1], state[2]
        return row["status"], row["note"]

    def views(self) -> list[dict]:
        now = self.clock()
        result = []
        for row in self.models.values():
            status, note = self.state(row, now)
            capability = self.capability(PREFIX + row["id"])
            result.append({**row, "id": PREFIX + row["id"], "provider": "third-party", "status": status,
                           "note": note, "ready": status in ROUTABLE and capability != "specialized",
                           "capability": capability})
        return result

    def capability(self, selection: str) -> str:
        model = selection.removeprefix(PREFIX)
        row = self.models.get(model, {})
        if row.get("capability") == "image" and model in IMAGE_MODELS:
            return "image"
        return "chat" if row.get("kind", "").startswith("Chat") else "specialized"

    def route(self, selection: str, *, capability: str = "chat") -> Upstream:
        model = selection.removeprefix(PREFIX)
        if not selection.startswith(PREFIX) or model not in self.models:
            raise NvidiaError(422, "Unknown hosted model.")
        status, note = self.state(self.models[model], self.clock())
        if status not in ROUTABLE:
            raise NvidiaError(429 if status == "busy" else 503, note)
        if self.capability(selection) != capability:
            raise NvidiaError(503, "This model does not serve that type of request.")
        url = f"{IMAGE_BASE}/{model}" if capability == "image" else BASE_URL
        return Upstream(url, model, self._key, service="nvidia")

    def quota(self) -> bool:
        now = self.clock()
        for window, duration in ((self.minute, 60), (self.day, 86400)):
            while window and now - window[0] >= duration:
                window.popleft()
        return len(self.day) < self.per_day and len(self.minute) < self.per_minute

    def reserve(self, model: str, *, capability: str = "chat") -> None:
        self.route(PREFIX + model, capability=capability)
        self.quota()
        now = self.clock()
        if len(self.day) >= self.per_day:
            note = "OpenLens reached its daily hosted request limit. Try again later."
            self.provider_override = (self.day[0] + 86400, "busy", note)
            raise NvidiaError(429, note)
        if len(self.minute) >= self.per_minute:
            note = "OpenLens reached its hosted request limit. Retry in a minute."
            self.provider_override = (self.minute[0] + 60, "busy", note)
            raise NvidiaError(429, note)
        self.minute.append(now)
        self.day.append(now)

    def alternatives(self, capability: str):
        if self.quota():
            now = self.clock()
            for model in dict.fromkeys((*FAST_ROUTES, *self.models)):
                row = self.models.get(model)
                selection = PREFIX + model
                if row and self.capability(selection) == capability and self.state(row, now)[0] == "working":
                    yield self.route(selection, capability=capability)

    def rejected(self, model: str, code: int, retry_after: str = "") -> NvidiaError:
        now = self.clock()
        if code == 429:
            wait = min(300, max(15, int(retry_after))) if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) < 8 else 60
            note = "The hosted service is rate limiting requests. Retry shortly or choose another model."
            self.provider_override = (now + wait, "busy", note)
            return NvidiaError(429, note)
        if code == 401:
            note = "The hosted service rejected this router’s credentials. Choose another model."
            self.provider_override = (now + 120, "unavailable", note)
        elif code == 410:
            note = "The hosted service reports this endpoint is gone. Choose another model."
            self.override[model] = (float("inf"), "deprecated", note)
        elif code in {403, 404, 500, 502, 503, 504}:
            note = "This hosted model is temporarily unavailable. Choose another model."
            self.override[model] = (now + 120, "unavailable", note)
        else:
            note = "The hosted service could not complete this request. Try again or choose another model."
        return NvidiaError(503, note)

    def interrupted(self, model: str, *, deadline: bool = False) -> NvidiaError:
        note = ("This hosted model did not answer before the deadline. Try again shortly or choose another model."
                if deadline else "This hosted model did not return a result. Try again shortly or choose another model.")
        self.override[model] = (self.clock() + 40, "unavailable", note)
        return NvidiaError(503, note)
