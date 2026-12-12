from collections import deque
from contextvars import ContextVar
import json
import math
from pathlib import Path
import statistics
import time


current = ContextVar("generation_telemetry", default=None)


class Metrics:
    def __init__(self, started=None):
        self.started = time.monotonic() if started is None else started
        self.first = None
        self.last = None
        self.text = ""
        self.exact_tokens = 0
        self.exact_calls = 0
        self.missing_calls = 0
        self.estimated_tokens = 0
        self.native_rate = None
        self.observed_upstream = False
        self.has_generation = False

    def observe(self, text="", now=None):
        timestamp = time.monotonic() if now is None else now
        self.observed_upstream = True
        self.has_generation = True
        if self.first is None:
            self.first = timestamp
        self.last = timestamp
        self.text += text

    def chunk(self, text, now=None):
        if not text:
            return
        timestamp = time.monotonic() if now is None else now
        if not self.observed_upstream:
            if self.first is None:
                self.first = timestamp
            self.last = timestamp
            self.text += text

    def usage(self, event):
        timings = event.get("timings") or {}
        usage = event.get("usage") or {}
        tokens = timings.get("predicted_n", usage.get("completion_tokens"))
        if isinstance(tokens, int) and not isinstance(tokens, bool) and tokens >= 0:
            self.exact_tokens += tokens
            self.exact_calls += 1
            self.has_generation = True
        rate = timings.get("predicted_per_second")
        if isinstance(rate, (float, int)) and math.isfinite(rate) and rate > 0:
            self.native_rate = rate

    def snapshot(self, model_id, backend_kind, *, final=False, now=None):
        timestamp = time.monotonic() if now is None else now
        exact = final and self.exact_calls and not self.missing_calls
        tokens = self.exact_tokens + self.estimated_tokens if final and self.exact_calls else math.ceil(len(self.text.encode("utf-8")) / 4)
        duration = max((self.last if self.last is not None else timestamp) - (self.first if self.first is not None else timestamp), 0.05)
        if not self.has_generation:
            model_id, backend_kind = "server_response", "fast_cpu"
        return {"ttft_ms": round((self.first - self.started) * 1000, 1) if self.first is not None else None,
                "total_ms": round((timestamp - self.started) * 1000, 1), "completion_tokens": tokens,
                "tok_per_sec": round(self.native_rate if final and self.native_rate else tokens / duration, 2) if self.has_generation else 0,
                "backend_kind": backend_kind, "model_id": model_id, "final": final,
                "tokens_estimated": not bool(exact), "generation_observed": self.has_generation}


class Summary:
    def __init__(self, path):
        self.path = Path(path)
        self.rows = {}
        try:
            data = json.loads(self.path.read_text(encoding="utf-8"))
            for model, rows in data.items():
                if isinstance(model, str) and isinstance(rows, list):
                    self.rows[model] = deque((row for row in rows[-50:] if isinstance(row, dict)
                                             and isinstance(row.get("tok_per_sec"), (int, float))
                                             and isinstance(row.get("ttft_ms"), (int, float))), maxlen=50)
        except (OSError, ValueError, AttributeError):
            pass

    def record(self, metrics):
        if metrics["ttft_ms"] is None or metrics.get("generation_observed") is False:
            return
        row = {key: metrics[key] for key in ("tok_per_sec", "ttft_ms", "completion_tokens", "backend_kind")}
        self.rows.setdefault(metrics["model_id"], deque(maxlen=50)).append(row)
        try:
            self.path.parent.mkdir(parents=True, exist_ok=True)
            temporary = self.path.with_suffix(".tmp")
            temporary.write_text(json.dumps({model: list(rows) for model, rows in self.rows.items()}), encoding="utf-8")
            temporary.replace(self.path)
        except OSError:
            pass

    def snapshot(self):
        return {model: {"avg_tok_s": round(statistics.mean(row["tok_per_sec"] for row in rows), 2),
                        "median_ttft_ms": round(statistics.median(row["ttft_ms"] for row in rows), 1),
                        "completions": len(rows), "backend_kind": rows[-1]["backend_kind"]}
                for model, rows in self.rows.items() if rows}
