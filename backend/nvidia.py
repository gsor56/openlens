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
                    or row["status"] not in ROUTABLE | {"deprecated", "unavailable", "unverified", "specialized", "api_only"}):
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
            return "setup", "This router has no NVIDIA Build key."
        for state in (self.override.get(row["id"]), self.provider_override):
            if state and now < state[0]:
                return state[1], state[2]
        return row["status"], row["note"]

    def views(self) -> list[dict]:
        now = self.clock()
        result = []
        for row in self.models.values():
            status, note = self.state(row, now)
            result.append({**row, "id": PREFIX + row["id"], "provider": "nvidia", "status": status,
                           "note": note, "ready": status in ROUTABLE})
        return result

    def route(self, selection: str) -> Upstream:
        model = selection.removeprefix(PREFIX)
        if not selection.startswith(PREFIX) or model not in self.models:
            raise NvidiaError(422, "Unknown NVIDIA model.")
        status, note = self.state(self.models[model], self.clock())
        if status not in ROUTABLE:
            raise NvidiaError(429 if status == "busy" else 503, note)
        return Upstream(BASE_URL, model, self._key, service="nvidia")

    def reserve(self, model: str) -> None:
        self.route(PREFIX + model)
        now = self.clock()
        for window, duration in ((self.minute, 60), (self.day, 86400)):
            while window and now - window[0] >= duration:
                window.popleft()
        if len(self.day) >= self.per_day:
            note = "OpenLens reached its NVIDIA daily request limit. Choose Fast CPU for now."
            self.provider_override = (self.day[0] + 86400, "busy", note)
            raise NvidiaError(429, note)
        if len(self.minute) >= self.per_minute:
            note = "OpenLens reached its NVIDIA request limit. Retry in a minute or choose Fast CPU."
            self.provider_override = (self.minute[0] + 60, "busy", note)
            raise NvidiaError(429, note)
        self.minute.append(now)
        self.day.append(now)

    def rejected(self, model: str, code: int, retry_after: str = "") -> NvidiaError:
        now = self.clock()
        if code == 429:
            wait = min(300, max(15, int(retry_after))) if retry_after.isascii() and retry_after.isdecimal() and len(retry_after) < 8 else 60
            note = "NVIDIA is rate limiting requests. Retry shortly or choose Fast CPU."
            self.provider_override = (now + wait, "busy", note)
            return NvidiaError(429, note)
        if code == 401:
            note = "NVIDIA Build rejected this router's credentials. Choose another model."
            self.provider_override = (now + 120, "unavailable", note)
        elif code == 410:
            note = "NVIDIA reports this endpoint is gone. Choose another model."
            self.override[model] = (float("inf"), "deprecated", note)
        elif code in {403, 404, 500, 502, 503, 504}:
            note = "NVIDIA is not serving this model to OpenLens right now. Choose another model."
            self.override[model] = (now + 120, "unavailable", note)
        else:
            note = "NVIDIA could not complete this request. Try again or choose another model."
        return NvidiaError(503, note)

    def interrupted(self, model: str, *, deadline: bool = False) -> NvidiaError:
        note = ("This NVIDIA model did not answer before the deadline. Try again shortly or choose another model."
                if deadline else "This NVIDIA model did not return an answer. Try again shortly or choose another model.")
        self.override[model] = (self.clock() + 40, "unavailable", note)
        return NvidiaError(503, note)
