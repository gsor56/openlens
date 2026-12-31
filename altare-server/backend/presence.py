"""Bounded, short-lived browser presence; no identities or chat data are retained."""

from __future__ import annotations

import asyncio
from dataclasses import dataclass
import time
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

PAGES = ("chat", "docs", "live", "home")
HEARTBEAT_SEC = 15
STALE_SEC = 35
PREWARM_SEC = 6
SESSION_PATTERN = r"^[a-zA-Z0-9_-]{20,64}$"
MAX_SESSIONS = 256


class PresenceFrame(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True)
    type: Literal["hello", "heartbeat"]
    session_id: str = Field(pattern=SESSION_PATTERN, max_length=64)
    page: Literal["chat", "docs", "live", "home"]
    visible: bool
    webdriver: bool
    interacted: bool


@dataclass
class Session:
    session_id: str
    page: str
    verified_human: bool
    connected_at: float
    last_seen: float
    subscriber: asyncio.Queue


class Presence:
    def __init__(self, gpu, router_status, metrics_status=lambda: {}):
        self.gpu = gpu
        self.router_status = router_status
        self.metrics_status = metrics_status
        self.sessions: dict[str, Session] = {}
        self.humans_since: float | None = None
        self.previous = None

    def prune(self, now):
        for session in list(self.sessions.values()):
            if now - session.last_seen > STALE_SEC:
                self.detach(session, now)

    def update(self, frame: PresenceFrame, subscriber: asyncio.Queue, now: float):
        session = self.sessions.get(frame.session_id)
        verified = frame.visible and not frame.webdriver and frame.interacted
        if session:
            if session.subscriber is not subscriber:
                return None
            session.page, session.verified_human, session.last_seen = frame.page, verified, now
        elif frame.type == "hello" and len(self.sessions) < MAX_SESSIONS:
            session = Session(frame.session_id, frame.page, verified, now, now, subscriber)
            self.sessions[frame.session_id] = session
        else:
            return None
        self.tally(now)
        return session

    def detach(self, session: Session, now: float):
        if self.sessions.get(session.session_id) is session:
            self.sessions.pop(session.session_id, None)
            self.tally(now)

    def tally(self, now: float):
        counts = dict.fromkeys(PAGES, 0)
        for session in self.sessions.values():
            if session.verified_human and now - session.last_seen <= STALE_SEC:
                counts[session.page] += 1
        total = sum(counts.values())
        if not total:
            self.humans_since = None
        elif self.humans_since is None:
            self.humans_since = now
        return total, counts

    def verified(self, session_id: str) -> bool:
        session = self.sessions.get(session_id)
        return bool(session and session.verified_human and time.monotonic() - session.last_seen <= STALE_SEC)

    def snapshot(self):
        now = time.monotonic()
        self.prune(now)
        total, counts = self.tally(now)
        return {"type": "presence", "active_humans": total, "pages": counts, "gpu": self.gpu.status(total, now=now),
                "router": self.router_status(), "metrics": self.metrics_status(), "heartbeat_sec": HEARTBEAT_SEC}

    def broadcast(self):
        snapshot = self.snapshot()
        if snapshot == self.previous:
            return
        self.previous = snapshot
        for session in self.sessions.values():
            if session.subscriber.full():
                session.subscriber.get_nowait()
            session.subscriber.put_nowait(snapshot)

    async def run(self):
        while True:
            self.broadcast()
            if self.humans_since is not None and time.monotonic() - self.humans_since >= PREWARM_SEC:
                await self.gpu.wake(automatic=True)
            await asyncio.sleep(1)
