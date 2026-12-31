import json
from pathlib import Path
import time


STATES = {"SLEEPING", "QUEUED_ON_KAGGLE", "BOOTING", "WARMING_UP", "LIVE", "COOLDOWN"}
BUSY = {"QUEUED_ON_KAGGLE", "BOOTING", "WARMING_UP", "LIVE"}


class GPUState:
    def __init__(self, path=None):
        self.path = Path(path) if path else None
        self.data = {"state": "SLEEPING", "model_id": None, "since": time.time(), "queued_since": None,
                     "manual_stop_hold": False, "last_heartbeat": None, "reason": "", "cooldown_until": 0}
        if self.path:
            try:
                stored = json.loads(self.path.read_text(encoding="utf-8"))
                if stored.get("state") in STATES:
                    self.data.update({key: stored[key] for key in self.data if key in stored})
            except (OSError, ValueError, AttributeError):
                pass

    @property
    def state(self):
        return self.data["state"]

    def save(self):
        if self.path:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps(self.data), encoding="utf-8")
            temporary.replace(self.path)

    def transition(self, state, *, reason="", model_id=None, now=None):
        if state not in STATES:
            raise ValueError("Unknown GPU state")
        timestamp = time.time() if now is None else now
        if state != self.state:
            self.data.update(state=state, since=timestamp)
        if model_id is not None:
            self.data["model_id"] = model_id
        self.data["reason"] = reason
        if state == "QUEUED_ON_KAGGLE" and self.data["queued_since"] is None:
            self.data["queued_since"] = timestamp
        if state in {"SLEEPING", "COOLDOWN"}:
            self.data.update(model_id=None, queued_since=None, last_heartbeat=None)
        if state == "COOLDOWN":
            self.data["cooldown_until"] = timestamp + 60
        if state == "LIVE":
            self.data["last_heartbeat"] = timestamp
        self.save()

    def tick(self, now=None):
        timestamp = time.time() if now is None else now
        reason = ""
        if self.state == "COOLDOWN" and timestamp >= self.data["cooldown_until"]:
            self.transition("SLEEPING", reason=self.data["reason"], now=timestamp)
        elif self.state == "QUEUED_ON_KAGGLE" and timestamp - self.data["queued_since"] >= 720:
            queue_reason = "Kaggle T4 queue timed out; existing session remains queued. Automatic retries paused."
            if not self.data["manual_stop_hold"] or self.data["reason"] != queue_reason:
                self.data.update(manual_stop_hold=True, reason=queue_reason)
                self.save()
        elif self.state == "LIVE" and timestamp - self.data["last_heartbeat"] >= 90:
            reason = "GPU missed 3 heartbeats (90s)"
        elif self.state in {"BOOTING", "WARMING_UP"} and timestamp - self.data["since"] >= 1200:
            reason = "GPU startup timed out"
        return reason

    def reconcile(self, status, *, now=None):
        if self.state not in BUSY - {"LIVE"}:
            return ""
        if status == "QUEUED":
            self.transition("QUEUED_ON_KAGGLE", model_id=self.data["model_id"], now=now)
        elif status == "RUNNING" and self.state != "WARMING_UP":
            self.transition("BOOTING", now=now)
        elif status in {"ERROR", "CANCEL_ACKNOWLEDGED", "COMPLETE", "CANCELED", "CANCELLED"}:
            return "Kaggle status: " + status + " before registration"
        return self.tick(now)
