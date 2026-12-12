"""Real cloud chat probes; never downloads weights or performs local inference."""
import argparse
import asyncio
import json
from pathlib import Path
import time
import uuid

import httpx
from websockets.asyncio.client import connect

from altare_ops import config


async def probe(client, endpoint, model, key, *, research=False):
    started = time.monotonic()
    payload = {"messages": [{"role": "user", "content": "Research https://openlens.cv/architecture/. Compare the router, Fast CPU, hosted API and Kaggle GPU roles; cite the page." if research else "Reply exactly PONG."}],
               "model": model, "client_id": "telemetry-" + uuid.uuid4().hex,
               "use_browser": research, "deep_read": research, "agent_mode": research}
    response = await client.post(endpoint + "/enqueue", json=payload)
    response.raise_for_status()
    ticket = response.json()["job_id"]
    events = []
    try:
        async with asyncio.timeout(240), connect(endpoint.replace("https://", "wss://") + "/ws/" + ticket,
                origin="https://openlens.cv", proxy=None, open_timeout=10, close_timeout=2) as socket:
            await socket.send(json.dumps({"type": "auth", "key": key}))
            assert json.loads(await socket.recv())["type"] == "ready"
            await socket.send(json.dumps({"type": "start"}))
            async for message in socket:
                event = json.loads(message)
                events.append(event)
                if event["type"] == "error":
                    statuses = [str(frame["upstream_status"]) for frame in events if "upstream_status" in frame]
                    raise RuntimeError(event.get("message", "Cloud inference failed") + (" (upstream HTTP " + ", ".join(statuses) + ")" if statuses else ""))
                if event["type"] == "done":
                    break
        assert events and events[-1]["type"] == "done", "Missing completion"
        summaries = [event for event in events if event["type"] == "metrics"]
        assert summaries and summaries[-1]["final"], "Missing locked metrics"
        metrics = summaries[-1]
        assert metrics["model_id"] == model and metrics["completion_tokens"] > 0
        assert metrics["ttft_ms"] >= 0 and metrics["total_ms"] >= metrics["ttft_ms"] and metrics["tok_per_sec"] > 0
        assert all(not event["final"] for event in summaries[:-1]), "Metrics unlocked after completion"
        assert any(event["type"] == "token" and event.get("content") for event in events), "No answer text"
        return {"model_id": model, "research": research, "metrics": metrics, "live_updates": len(summaries) - 1,
                "wall_ms": round((time.monotonic() - started) * 1000, 1),
                "route": next((event for event in events if event.get("phase") == "model_route"), None)}
    finally:
        await client.delete(endpoint + "/jobs/" + ticket)


async def main(args):
    key = config(args.env).get("OPENLENS_API_SECRET", "") if args.env else ""
    headers = {"Authorization": "Bearer " + key} if key else {}
    async with httpx.AsyncClient(headers=headers, timeout=20, follow_redirects=False) as client:
        health = (await client.get(args.endpoint + "/health")).raise_for_status().json()
        models = args.model or ["fast", *(row["id"] for row in health["models"]
                               if row["id"].startswith("nvidia:") and row.get("ready") and row.get("capability") == "chat")]
        results = []
        for model in models:
            try:
                result = await probe(client, args.endpoint, model, key, research=args.research)
            except (Exception, TimeoutError) as error:
                result = {"model_id": model, "error": str(error).replace(key, "[redacted]") if key else str(error)}
            results.append(result)
            print(json.dumps(result), flush=True)
        if args.output:
            Path(args.output).write_text(json.dumps(results, indent=2), encoding="utf-8")
        if any("error" in result for result in results):
            raise SystemExit(1)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--endpoint", required=True)
    parser.add_argument("--env")
    parser.add_argument("--model", action="append")
    parser.add_argument("--research", action="store_true")
    parser.add_argument("--output")
    asyncio.run(main(parser.parse_args()))
