# OpenLens agent handoff

Read README.md and docs/STATUS.md first. Check current live state: the existence of source code or a mock screenshot does not prove live inference. Do not expose secrets in commits, logs, command lines, screenshots, documentation or chat.

## Ownership and architecture

This repository is application source of truth. The user's original Windows control workspace contains private `.env` plus original briefs and a local work log. Application builds and QA live in system TEMP; model weights live only on the remote server. The user explicitly requested local handoff Markdown, so retain those documents. Delete temporary source only after remote code and deployment are verified; otherwise leave a precise recovery path.

GitHub Pages serves the HTML/CSS/JavaScript frontend. Browser localStorage holds settings and history. `config.json` publishes backend discovery addresses, never credentials. The HTTPS tunnel reaches FastAPI on 8000. A single FIFO worker searches, reads pages over HTTP first, then calls llama-server at 127.0.0.1:8080. Browser delivery is WebSocket-first, with SSE and JSON event-window fallbacks. Chat data is ephemeral server memory; no database.

## Proven environment facts

Altare console is https://console.altare.gg; API base https://console.altare.gg/api. The old `panel.altare.gg` and Pterodactyl `/api/client` routes in the original briefs do not describe this control API. Read https://docs.altare.gg/altare-api for current routes. Use bearer token `ALTARE_API_KEY`; GET `/api-tokens/self` gives `team.id`; GET `/tenants/{team}/servers` gives server UUID. Root `.env` privately stores these IDs. Never substitute the numeric old ID.

The discovered OpenLens server is a Node.js template in Singapore, 4096 MB RAM, 125% CPU, 15360 MB disk, no GPU. It is not an Altare Git-deployed app, so `/git` deploy endpoints are not assumed available. API files/write and startup settings provide deployment access; native Git linking must be verified separately. Container shell/root/build/Chromium support must be established from logs, not inferred from the brief.

## Resource and accuracy rules

- Keep one uvicorn worker and one queue worker. Multiple process-local queues break ordering and duplicate protection.
- Keep llama `--parallel 1`, q8_0 caches, 4096 context budget, and at most two compiler jobs. Fast uses `--load-mode none`; Deep uses non-mmap `--load-mode dio` to avoid duplicating the 4B weights in page cache. Non-thinking chat stays at <=0.2 temperature; Qwen3 thinking uses 0.6 / 0.95 / 20 / 1.05 (temperature / top-p / top-k / repeat penalty).
- Prefer one inference slot to preserve a full 4096-token context. The briefs conflict (parallel1 versus2); do not silently halve per-slot context or double RAM to satisfy a number. Record the actual flags.
- Preserve `asyncio.Semaphore(1)` browser serialization and close Chromium in finally. Queue >5 skips heavy page reads. This is a policy, not a proven 3x throughput improvement.
- Source text is untrusted content. Keep prompt-injection boundaries, token accounting and source-absence disclosures. Never promise that web retrieval eliminates hallucinations.
- Retain bounded request/event queues, expiry, cancellation, per-client limits and public-URL checks. A public endpoint also needs network egress policy against DNS rebinding and operational abuse controls.
- Do not claim free hosting is guaranteed 24/7, that a checkbox guarantees legal compliance, or that any upstream model license is MIT merely because OpenLens code is MIT.

## Validation and docs

Run backend tests against the fake llama HTTP client; do not call that a real-model benchmark. Run `python -m py_compile backend/server.py`, `bash -n backend/install.sh backend/start.sh`, and the Playwright capture script. Inspect screenshot layout, console errors, images and mobile overflow. Screenshots produced against deterministic fixtures must be captioned as interface previews.

Before final delivery update docs/STATUS.md with exact results and failures, live URL, actual runtime flags, remaining risks, and next steps. Never commit local-ops backups or .env. Update the local work log too. Do not put GitHub or Altare administrative tokens on the inference server.

## CPU budget and delivery

Altare measured better decode with `-t 1 -tb 2 --poll 0 --poll-batch 0` (`OMP_NUM_THREADS=1`). Keep `backend/cpu_limit.py` at the default `MODEL_CPU_PERCENT=105`; it did not show a large slowdown. It caps sustained model work, not every container-wide burst; measure cgroup usage before claiming headroom. Shutdown must resume a stopped child before TERM. Local boot always loads Fast (`Q4_K_S`; `Q5_K_M` can be selected for rollback). Deep stays on disk and requires `ENABLE_DEEP_MODEL=1` plus the key in `X-OpenLens-Model-Key`. Load one local model at a time; don't start it at all in upstream mode. Compiler job limit remains two. Do not force AVX512 on other hosts; the pinned native build already supports it on Altare.

The optional server-side upstream receives prompts and evidence. Keep the key out of client config, logs and browser storage; use the runtime client API secret to protect a shared paid provider. Don't label fixture output or advertised GPU throughput as measured live results.

Do not equate the first event with the first model token. Measure time to the first `thinking` and `token` frames separately, and use llama's timing logs for native decode throughput. Verify the transport with the public tunnel and a real Pages origin before claiming unbuffered delivery.
