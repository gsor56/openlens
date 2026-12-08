"""Live OpenLens smoke check; prints metrics, never response/prompt/secret text.

Usage: python scripts/live_smoke.py https://backend.example [--web]
Optional API_SECRET (or OPENLENS_API_SECRET) environment variable.
Exit 0 means model token streaming completed and the requested assertions passed.
"""
from __future__ import annotations

import argparse
import asyncio
import contextlib
import json
import os
import secrets
import sys
import time
from urllib.parse import urlsplit

import httpx


async def check(base: str, web: bool, deep_read: bool = False) -> int:
    started = time.monotonic()
    phrase = "OpenLens is online."
    report = {"check": "web_grounding" if web else "model_stream", "passed": False,
              "health": None, "enqueue_status": None, "stream_status": None,
              "event_types": [], "token_chars": 0, "sources": 0,
              "first_token_sec": None, "done": False, "cancelled_or_released": False,
              "deep_read": deep_read, "phases": []}
    token = os.getenv("API_SECRET", os.getenv("OPENLENS_API_SECRET", ""))
    headers = {"Authorization": "Bearer " + token} if token else {}
    job_id = None
    output = []
    seen = set()
    async with httpx.AsyncClient(headers=headers, trust_env=False,
                                 timeout=httpx.Timeout(300, connect=20)) as client:
        try:
            async with asyncio.timeout(300):
                response = await client.get(base + "/health")
                response.raise_for_status()
                health = response.json()
                report["health"] = {key: health.get(key) for key in (
                    "status", "model_ready", "browser_available", "mode", "queue_size", "active_jobs")}
                if health.get("status") != "ok" or health.get("model_ready") is False:
                    raise RuntimeError("model_not_ready")
                prompt = "What is NASA? Cite source." if web else "Reply with exactly: " + phrase
                response = await client.post(base + "/enqueue", json={
                    "messages": [{"role": "user", "content": prompt}],
                    "client_id": "live-smoke-" + secrets.token_hex(12),
                    "use_browser": web, "deep_read": web and deep_read, "temperature": 0.0,
                })
                report["enqueue_status"] = response.status_code
                response.raise_for_status()
                job_id = response.json()["job_id"]
                async with client.stream("GET", base + "/stream/" + job_id) as stream:
                    report["stream_status"] = stream.status_code
                    stream.raise_for_status()
                    async for line in stream.aiter_lines():
                        if not line.startswith("data:"):
                            continue
                        event = json.loads(line[5:].strip())
                        kind = event.get("type", "unknown")
                        if kind not in seen:
                            seen.add(kind)
                            report["event_types"].append(kind)
                        if kind == "status" and event.get("phase"):
                            report["phases"].append({key: event[key] for key in (
                                "phase", "duration_ms", "elapsed_ms", "llm_rewrite", "search_skipped"
                            ) if key in event})
                        if kind == "token":
                            content = event.get("content", "")
                            if report["first_token_sec"] is None:
                                report["first_token_sec"] = round(time.monotonic() - started, 3)
                            output.append(content)
                            report["token_chars"] += len(content)
                        elif kind == "sources":
                            sources = event.get("sources", [])
                            report["sources"] = len(sources)
                            report["source_urls_public"] = all(
                                urlsplit(source.get("url", "")).scheme in {"https", "http"}
                                and bool(urlsplit(source.get("url", "")).hostname)
                                for source in sources
                            )
                        elif kind == "error":
                            raise RuntimeError("backend_terminal_error")
                        elif kind == "done":
                            report["done"] = True
                            break
                text = "".join(output).strip()
                if web:
                    report["citation_present"] = "[Source " in text
                    report["answer_mentions_nasa"] = "nasa" in text.lower() or "national aeronautics" in text.lower()
                    report["passed"] = bool(report["done"] and report["sources"] > 0
                                            and report["token_chars"] > 0 and report["citation_present"]
                                            and report["answer_mentions_nasa"])
                else:
                    report["expected_phrase_exact"] = text == phrase
                    report["expected_phrase_present"] = phrase in text
                    report["passed"] = bool(report["done"] and report["expected_phrase_exact"])
                if not report["passed"]:
                    report["failure"] = "live_assertion_failed"
        except (Exception, asyncio.CancelledError) as error:
            # Error strings may embed URLs or request data: report only a safe
            # category or one of this script's deliberately generic markers.
            report["failure"] = (str(error) if isinstance(error, RuntimeError)
                                 else type(error).__name__)
        finally:
            if job_id:
                with contextlib.suppress(Exception, asyncio.CancelledError):
                    response = await client.delete(base + "/jobs/" + job_id, timeout=10)
                    report["cancelled_or_released"] = response.status_code == 200
            report["elapsed_sec"] = round(time.monotonic() - started, 3)
            print(json.dumps(report, indent=2), flush=True)
    return 0 if report["passed"] else 1


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("endpoint", help="Backend origin, without a trailing /health path")
    parser.add_argument("--web", action="store_true", help="Require real sources and an inline citation")
    parser.add_argument("--deep-read", action="store_true", help="Also request the optional slower Chromium page read")
    args = parser.parse_args()
    parts = urlsplit(args.endpoint)
    if parts.scheme not in {"http", "https"} or not parts.hostname or parts.username or parts.password:
        parser.error("endpoint must be an HTTP(S) origin without credentials")
    sys.exit(asyncio.run(check(args.endpoint.rstrip("/"), args.web, args.deep_read)))


if __name__ == "__main__":
    main()
