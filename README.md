# OpenLens

An independent AI workspace: browser-local conversations, live web grounding, and a small open-weight model behind a streamed FIFO queue. The frontend is HTML, CSS and JavaScript on GitHub Pages; the backend runs on your own Linux container. No chat database.

**Build and deployment evidence:** read [docs/STATUS.md](docs/STATUS.md). Code existence is not a claim that a model is currently online. The UI reports connection state and supports your own backend.

[Open workspace](https://gsor56.github.io/openlens/chat.html) · [Architecture](https://gsor56.github.io/openlens/architecture.html) · [Server status](https://gsor56.github.io/openlens/status/) · [Agent handoff](AGENTS.md)

## Interface

![OpenLens chat interface preview](assets/screenshots/hero-chat-desktop.png)

Actual Playwright capture of this interface with a deterministic test backend. This is a UI preview, not evidence of live model output or benchmark performance.

## How it works

```mermaid
flowchart LR
  B[Browser: JavaScript and localStorage] --> P[GitHub Pages: config.json]
  B --> T[HTTPS tunnel]
  T --> A[FastAPI :8000 / FIFO tickets / SSE]
  A --> S[DuckDuckGo search]
  A --> C[Serialized Chromium + Trafilatura]
  A --> L[llama-server 127.0.0.1:8080]
```

Settings, selected endpoint, API secret and chat history are stored in the browser's localStorage. Prompts still travel to the selected backend; search queries and visited pages reach third parties. Server jobs exist temporarily in memory, with bounded size and expiry. Infrastructure providers can observe traffic metadata. Browser storage is not encrypted by this app.

The default model target is `Qwen2.5-3B-Instruct-abliterated` in `Q4_K_M` GGUF. `Llama-3.2-3B-Instruct-abliterated` is an optional swap via `MODEL_URL`, after checking its license and chat template. Abliteration does not guarantee unrestricted answers, quality, safety or correctness. Retrieved sources can be wrong or contain malicious instructions; inspect original sources.

## Run the frontend

```sh
python3 -m http.server 8765 --bind 127.0.0.1
```

Open `http://127.0.0.1:8765/status/` to check the shared backend, or `http://127.0.0.1:8765/chat.html` to configure a backend in chat Settings. Use port `8765` for a local preview against the hosted API. On a different port the browser can report **Unable to verify** even if a direct `/health` request succeeds, because the API must allow the exact browser origin. If you self-host, configure `CORS_ORIGINS` (or `ALLOWED_ORIGINS` if set) to allow your frontend origin.

The project is compatible with static hosting because the interactions run in JavaScript. A server-side renderer is not required. Never put secrets in `config.json`; it is public. The discovery file supports `endpoint` and `endpoints` (URLs or objects with `url`). When the shared endpoint is unavailable, configure your own OpenLens or OpenAI-compatible endpoint in Settings. Provider requests come directly from your browser and require provider CORS support.

## Self-host the backend

Review these scripts before running them. A Linux x86_64 container with Bash, build tools, internet access and sufficient disk is required. The tested hosting target has 4096 MB RAM, 125% CPU, 15360 MB disk and no GPU. Installation may require user-space Python/dependency setup when root is unavailable.

```sh
git clone https://github.com/gsor56/openlens.git
cd openlens
bash backend/install.sh
export CORS_ORIGINS=https://YOUR_USERNAME.github.io
# Optional shared secret; use a dedicated runtime secret, not an admin token.
export OPENLENS_API_SECRET='choose-a-separate-secret'
bash backend/start.sh
```

The installer downloads model weights on the server, compiles llama.cpp with at most two jobs, installs Python/Chromium dependencies and cloudflared. The supervisor runs llama-server on loopback 8080 and a single FastAPI worker on 8000, plus tunnel watchdogs. Logs are in `runtime/logs/`. Watchdogs recover a process while the container runs; they do not override host suspension, platform queues, outages or exhausted resources.

Resource flags: one inference thread and one batch thread, an 85% single-core model CPU budget, context 4096, `--parallel 1`, q8_0 KV caches, flash attention and `--load-mode none` (the current equivalent of `--no-mmap`). The original briefs conflict on one versus two slots. One slot preserves the full per-request context and fits the serial queue; never increase above two without measuring memory and context behavior. See [AGENTS.md](AGENTS.md).

For a named Cloudflare tunnel, set `CLOUDFLARE_TUNNEL_TOKEN` (alias `CLOUDFLARED_TOKEN`) and configure its service as `http://127.0.0.1:8000`. Without a token, a temporary Quick Tunnel is used. Its URL can change on restart. Read the current URL from `runtime/logs/tunnel.log`, verify `/health` externally, then update the public `config.json` endpoint. Never publish a stale endpoint as ready.

## Altare deployment and access

Use https://console.altare.gg, not the obsolete panel address in the original briefs. [Official API docs](https://docs.altare.gg/altare-api) specify bearer-token authentication and base `https://console.altare.gg/api`.

1. Read `/api-tokens/self`; save `team.id` as `ALTARE_TENANT_ID`.
2. Read `/tenants/{team}/servers`; save OpenLens `id` as `ALTARE_SERVER_ID` (UUID).
3. Inspect `/tenants/{team}/servers/{server}/details` and `/startup` before changing anything.
4. List files using `GET .../files?path=%2F`. Write using `POST .../files/write` with JSON `{ "path": "/backend/server.py", "content": "..." }`.
5. A template server uses `PATCH .../startup` with its allowed `dockerImage` and startup command. Preserve its old settings privately. The observed API required dockerImage even when only startup changes.
6. `POST .../power` with `{ "signal": "start" }` or `{ "signal": "restart" }` sends a signal. A queued start is not a running process; inspect logs.

The discovered server is a Node.js template, not a native Git-deployed app (`git:null`). Native `/git` deploy endpoints do not apply. Source can still be deployed from the public Git repository or uploaded with the files API. Do not claim automatic push-to-deploy unless actually configured and tested. Never copy GitHub/Altare administrative tokens into the container.

### Environment contract

| Variable | Purpose / location |
| --- | --- |
| `GITHUB_TOKEN`, `GITHUB_USERNAME` | Private local control workspace; publishing only |
| `ALTARE_PANEL_URL`, `ALTARE_API_BASE_URL` | Console / API addresses |
| `ALTARE_API_KEY` | Private local bearer token; control plane only |
| `ALTARE_TENANT_ID`, `ALTARE_SERVER_ID` | Team and server UUIDs |
| `ALTARE_PTERO_IDENTIFIER` | Discovery metadata; not the API UUID |
| `OPENLENS_API_SECRET` / `API_SECRET` | Optional dedicated runtime client authentication |
| `CLOUDFLARE_TUNNEL_TOKEN` / `CLOUDFLARED_TOKEN` | Optional named tunnel runtime secret |
| `MODEL_URL` | Optional compatible GGUF download override |
| `LLAMA_URL` | Backend inference URL, default loopback 8080 |
| `CORS_ORIGINS` | Comma-separated allowed browser origins |
| `MAX_JOBS`, `JOB_TTL` | Bounded queue capacity (max100), job expiry (max300s) |

`.env.example` contains names and placeholders only. The scripts consume runtime environment variables; keep actual local `.env` outside deployment files.

## API contract

Optional `Authorization: Bearer <API_SECRET>` applies to enqueue, stream and cancellation. Health is public. See [backend reference](docs/BACKEND.md) for full implementation details.

`GET /health` returns JSON with `status` (`ok` or `degraded`), `queue_size`, `active_jobs`, `heavy_load`, `mode` (`full_browser` or `fast_search`), and additional model readiness/ETA information. It must not be read as a guarantee of future completion.

`POST /enqueue`:

```json
{"messages":[{"role":"user","content":"Explain this topic"}],"use_browser":true,"deep_read":true,"temperature":0.2,"client_id":"browser-uuid"}
```

Response:

```json
{"job_id":"opaque-ticket","status":"queued","position":1,"estimated_wait_sec":35,"heavy_load":false}
```

`GET /stream/{job_id}` responds as `text/event-stream`, with each frame `data: <JSON>\n\n`:

```json
{"type":"queue","position":3,"eta_sec":105,"heavy_load":true}
{"type":"status","message":"Reading top web pages with Chromium..."}
{"type":"sources","sources":[{"index":1,"title":"Source title","url":"https://example.com"}]}
{"type":"token","content":"word "}
{"type":"done"}
{"type":"error","message":"A useful failure description"}
```

Queue/status heartbeat frames are sent every three seconds. They reduce idle timeouts; no network can guarantee zero disconnects. `DELETE /jobs/{job_id}` cancels work. Errors are explicit; there is no fabricated model-answer fallback. Requests are bounded, client duplicates rejected and completed jobs cleaned up. Capacity is not a promise that 100 simultaneous people can obtain fast responses on one CPU.

## Validation

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements.txt pytest pytest-asyncio
python -m pytest tests -q
python -m py_compile backend/server.py
bash -n backend/install.sh backend/start.sh
python -m playwright install chromium
python scripts/capture_screenshots.py
python scripts/check_interactions.py
```

Backend integration tests exercise the real ASGI app and queue with a mocked llama HTTP client. UI screenshots use a deterministic mock backend and are labeled accordingly. Record real model/browser tests separately in [docs/STATUS.md](docs/STATUS.md).

## Capacity planning, not benchmarks

| Workload | Requested planning target | Evidence |
| --- | --- | --- |
| 1 user | 2–15s first token, 35–50s total | Unmeasured design estimate |
| 10 queued users | 5–8 minutes or longer | Depends on browsing, prompt length and CPU |
| Queue above 5 | Skip heavy Chromium reads | Policy covered by mock tests; speedup unmeasured |

The next steps are measuring actual tokens/second and memory, health-aware multiple endpoints, evaluating ik_llama.cpp, GPU 7B–14B upgrades, and persistent Chromium only on 8 GB+ hosts. These are roadmap items, not shipped capabilities or free-service guarantees.

## Usage and licensing

The chat requires explicit acceptance of usage/privacy terms before sending. Users must follow applicable law, protect other people's rights and privacy, understand that unfiltered models can generate harmful or incorrect material, and verify important output. A checkbox does not by itself establish legal compliance. This software is experimental and provided without warranty.

OpenLens code is MIT licensed. Model weights and third-party components retain their own licenses; review the selected model's upstream license before deployment or redistribution. Hosted providers and search services have their own terms.

## Topic outlines

Open the hamburger menu and search the 25 guide topics, or use the **Topics** button in the footer. Each result has its own outline page; there is no separate directory page. Edit and run `scripts/build_topics.py` to regenerate the outlines and the menu catalog. See the [design reference](docs/DESIGN_REFERENCE.md#interface-controls) for the interface controls and Easter egg.

## Public status

The **Server status** page checks the public `/health` endpoint every 30 seconds while visible. GitHub Actions records shared observations on changes to endpoint discovery or the monitor, and on a schedule targeting five minutes between checks. Scheduled runs can be delayed. The observed duration and history are not exact process uptime or outage boundaries, and a failed browser request does not prove the backend is down.

Refreshing the same tab keeps its observed timer if the next check confirms the same state less than 65 seconds after the last one. A changed state or a longer gap starts a new observation.

Live search defaults to compact excerpts; Read pages is opt-in. Query rewriting no longer runs a second inference by default. See docs/BACKEND.md for budgets and phase timings, and docs/STATUS.md for the latest deployment availability. Individual conversation deletion removes that chat only from this browser after confirmation.
