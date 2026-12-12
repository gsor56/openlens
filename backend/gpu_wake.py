"""Durable, single-slot admission for unattended Kaggle wakes."""

from contextlib import closing, contextmanager, nullcontext
from dataclasses import dataclass
import hashlib
import hmac
import os
from pathlib import Path
import re
import sqlite3
from threading import Lock

KEY = re.compile(r"[A-Za-z0-9_-]{32,128}")
WAKE_TOKEN_TTL = 1200
BOOT_DEADLINE = 1200
WAKE_COOLDOWN = 180
KERNEL_TIMEOUT = 7200
STORAGE_ERRORS = (OSError, sqlite3.Error)


def digest(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


@dataclass(frozen=True)
class WakeState:
    model_id: str | None
    issued_at: float | None
    boot_until: float | None
    cooldown_until: float
    lease_until: float
    expired: str = ""


class WakeLedger:
    def __init__(self, path: Path | None):
        self.path = path
        self.memory = sqlite3.connect(":memory:", check_same_thread=False) if path is None else None
        self.lock = Lock()
        self.initialized = False

    @contextmanager
    def transaction(self, *, write: bool = False):
        with self.lock:
            if self.path is not None:
                if not self.initialized:
                    self.path.parent.mkdir(mode=0o700, parents=True, exist_ok=True)
                    if os.name == "posix":
                        with os.fdopen(os.open(self.path, os.O_CREAT | os.O_NOFOLLOW | os.O_RDWR, 0o600), "rb") as file:
                            os.fchmod(file.fileno(), 0o600)
                connection = closing(sqlite3.connect(self.path, timeout=0.25))
            else:
                connection = nullcontext(self.memory)
            with connection as db, db:
                db.row_factory = sqlite3.Row
                if not self.initialized:
                    db.executescript("""
                        CREATE TABLE IF NOT EXISTS wake_tokens (
                            token_id TEXT PRIMARY KEY, model_id TEXT NOT NULL,
                            issued_at REAL NOT NULL, expires_at REAL NOT NULL,
                            used INTEGER NOT NULL DEFAULT 0, worker_id TEXT UNIQUE, boot_until REAL
                        );
                        CREATE TABLE IF NOT EXISTS wake_gate (
                            slot INTEGER PRIMARY KEY CHECK (slot = 1), cooldown_until REAL NOT NULL,
                            lease_id TEXT, worker_id TEXT, lease_until REAL NOT NULL DEFAULT 0
                        );
                        INSERT OR IGNORE INTO wake_gate(slot, cooldown_until) VALUES (1, 0);
                        CREATE TABLE IF NOT EXISTS wake_aborted (credential TEXT PRIMARY KEY, until REAL NOT NULL);
                    """)
                    self.initialized = True
                db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
                yield db

    @staticmethod
    def active(db, now):
        return db.execute("""SELECT model_id, issued_at, boot_until FROM wake_tokens
            WHERE (used = 0 AND expires_at > ?) OR (worker_id IS NOT NULL AND boot_until > ?)
            LIMIT 1""", (now, now)).fetchone()

    def state(self, now: float) -> WakeState:
        with self.transaction() as db:
            gate = db.execute("SELECT cooldown_until, lease_until FROM wake_gate").fetchone()
            active = self.active(db, now)
            if active:
                return WakeState(*active, *gate)
            last = db.execute("SELECT used, worker_id FROM wake_tokens ORDER BY issued_at DESC LIMIT 1").fetchone()
            expired = ("boot" if last["worker_id"] is not None else "token" if not last["used"] else "") if last else ""
            return WakeState(None, None, None, *gate, expired)

    def issue(self, token: str, model_id: str, now: float) -> bool:
        with self.transaction(write=True) as db:
            gate = db.execute("SELECT cooldown_until, lease_until FROM wake_gate").fetchone()
            if max(gate) > now or self.active(db, now):
                return False
            db.execute("DELETE FROM wake_tokens WHERE COALESCE(boot_until, expires_at) < ?", (now - 86400,))
            db.execute("INSERT INTO wake_tokens(token_id, model_id, issued_at, expires_at) VALUES (?, ?, ?, ?)",
                       (digest(token), model_id, now, now + WAKE_TOKEN_TTL))
            db.execute("UPDATE wake_gate SET cooldown_until = ?", (now + WAKE_COOLDOWN,))
            return True

    @staticmethod
    def token_problem(db, token_id, model_id, now):
        grant = db.execute("SELECT model_id, expires_at, used FROM wake_tokens WHERE token_id = ?", (token_id,)).fetchone()
        if not grant:
            return "unknown_token"
        if grant["model_id"] != model_id:
            return "model_mismatch"
        if grant["used"]:
            return "token_replayed"
        if now >= grant["expires_at"]:
            return "token_expired"
        return ""

    def claim(self, model_id: str, token: str, worker: str, now: float) -> str:
        if not token or not KEY.fullmatch(token):
            return "missing_token" if not token else "malformed_token"
        if not KEY.fullmatch(worker) or hmac.compare_digest(worker, token):
            return "invalid_worker_key"
        with self.transaction(write=True) as db:
            token_id, worker_id = digest(token), digest(worker)
            problem = self.token_problem(db, token_id, model_id, now)
            if problem:
                return problem
            if db.execute("SELECT 1 FROM wake_tokens WHERE worker_id = ?", (worker_id,)).fetchone():
                return "worker_key_reused"
            db.execute("UPDATE wake_tokens SET used = 1, worker_id = ?, boot_until = ? WHERE token_id = ?",
                       (worker_id, now + BOOT_DEADLINE, token_id))
            return ""

    @classmethod
    def registration_problem(cls, db, model_id, token, bearer, now):
        if token is not None:
            if not KEY.fullmatch(token):
                return "malformed_token"
            problem = cls.token_problem(db, digest(token), model_id, now)
            if problem:
                return problem
        elif bearer:
            if not KEY.fullmatch(bearer):
                return "malformed_worker_key"
            grant = db.execute("SELECT model_id, boot_until FROM wake_tokens WHERE worker_id = ?",
                               (digest(bearer),)).fetchone()
            if not grant or grant["model_id"] != model_id:
                return "unclaimed_worker_key"
            if now >= grant["boot_until"]:
                return "boot_expired"
        elif cls.active(db, now):
            return "wake_in_progress"
        if db.execute("SELECT lease_until FROM wake_gate").fetchone()[0] > now:
            return "worker_already_registered"
        return ""

    def check_registration(self, model_id: str, token: str | None, bearer: str, now: float) -> str:
        with self.transaction() as db:
            return self.registration_problem(db, model_id, token, bearer, now)

    def register(self, model_id: str, token: str | None, bearer: str, lease: str, worker: str, now: float) -> str:
        with self.transaction(write=True) as db:
            problem = self.registration_problem(db, model_id, token, bearer, now)
            if problem:
                return problem
            if token is not None:
                db.execute("UPDATE wake_tokens SET used = 1 WHERE token_id = ?", (digest(token),))
            elif bearer:
                db.execute("UPDATE wake_tokens SET worker_id = NULL, boot_until = NULL WHERE worker_id = ?", (digest(bearer),))
            db.execute("UPDATE wake_gate SET lease_id = ?, worker_id = ?, lease_until = ?",
                       (digest(lease), digest(worker), now + KERNEL_TIMEOUT))
            return ""

    def unregister(self, lease: str, bearer: str, shared: bool, now: float) -> bool:
        with self.transaction(write=True) as db:
            gate = db.execute("SELECT lease_id, worker_id FROM wake_gate").fetchone()
            if gate["lease_id"] is None:
                return shared
            if not (hmac.compare_digest(gate["lease_id"], digest(lease)) and
                    (shared or (bearer and hmac.compare_digest(gate["worker_id"], digest(bearer))))):
                return False
            db.execute("UPDATE wake_gate SET lease_id = NULL, worker_id = NULL, lease_until = 0, cooldown_until = ?",
                       (now + WAKE_COOLDOWN,))
            return True

    def credential(self, token: str, bearer: str, now: float) -> str:
        supplied = token or bearer
        if not supplied or not KEY.fullmatch(supplied):
            return "invalid"
        credential = digest(supplied)
        with self.transaction() as db:
            if db.execute("SELECT 1 FROM wake_aborted WHERE credential = ? AND until > ?", (credential, now)).fetchone():
                return "aborted"
            if token:
                row = db.execute("SELECT 1 FROM wake_tokens WHERE token_id = ? AND (expires_at > ? OR boot_until > ?)",
                                 (credential, now, now)).fetchone()
            else:
                row = db.execute("SELECT 1 FROM wake_tokens WHERE worker_id = ? AND boot_until > ?", (credential, now)).fetchone()
                row = row or db.execute("SELECT 1 FROM wake_gate WHERE worker_id = ? AND lease_until > ?", (credential, now)).fetchone()
            return "valid" if row else "invalid"

    def terminate(self, now: float, cooldown=60):
        with self.transaction(write=True) as db:
            db.execute("DELETE FROM wake_aborted WHERE until <= ?", (now,))
            for row in db.execute("SELECT token_id, worker_id FROM wake_tokens WHERE expires_at > ? OR boot_until > ?", (now, now)).fetchall():
                for credential in row:
                    if credential:
                        db.execute("INSERT OR REPLACE INTO wake_aborted VALUES (?, ?)", (credential, now + KERNEL_TIMEOUT))
            worker = db.execute("SELECT worker_id FROM wake_gate").fetchone()[0]
            if worker:
                db.execute("INSERT OR REPLACE INTO wake_aborted VALUES (?, ?)", (worker, now + KERNEL_TIMEOUT))
            db.execute("UPDATE wake_tokens SET used = 1, worker_id = NULL, boot_until = NULL, expires_at = MIN(expires_at, ?)", (now,))
            db.execute("UPDATE wake_gate SET lease_id = NULL, worker_id = NULL, lease_until = 0, cooldown_until = ?", (now + cooldown,))
