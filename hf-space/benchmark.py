"""Opt-in benchmark client; sends inference only to the remote Space."""
import argparse
import json
import os
import statistics
import time
import urllib.request


def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("--live", action="store_true", help="explicitly allow real remote inference requests")
    parser.add_argument("--runs", type=int, default=5)
    args = parser.parse_args()
    base = os.environ.get("SPACE_API_URL", "").rstrip("/")
    key = os.environ.get("SPACE_API_KEY", "")
    if not args.live or not base or not key:
        raise SystemExit("Set SPACE_API_URL and SPACE_API_KEY and pass --live after grant approval.")
    if not 1 <= args.runs <= 20:
        raise SystemExit("--runs must be between 1 and 20")
    samples = []
    for index in range(args.runs):
        body = json.dumps({"messages": [{"role": "user", "content": "Reply with the word ready."}],
                           "max_tokens": 32, "stream": False}).encode()
        request = urllib.request.Request(base + "/v1/chat/completions", data=body, headers={
            "Authorization": "Bearer " + key, "Content-Type": "application/json"})
        started = time.perf_counter()
        with urllib.request.urlopen(request, timeout=240) as response:
            payload = json.load(response)
        elapsed = time.perf_counter() - started
        count = payload.get("usage", {}).get("completion_tokens")
        if not isinstance(count, int) or count <= 0:
            raise SystemExit("Upstream omitted exact completion_tokens; refusing to invent a rate.")
        samples.append({"run": index + 1, "total_seconds": elapsed, "completion_tokens": count,
                        "tokens_per_second": count / elapsed})
    rates = [sample["tokens_per_second"] for sample in samples]
    print(json.dumps({"samples": samples, "median_tok_s": statistics.median(rates),
                      "note": "TTFT and GPU/host memory require native server and device telemetry."}, indent=2))


if __name__ == "__main__":
    main()
