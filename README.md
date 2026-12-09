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
  T --> A[FastAPI :8000 / FIFO tickets / WebSocket first]
  A --> S[Public web search providers]
  A --> C[HTTP and Trafilatura / optional Chromium]
  A --> L[llama-server 127.0.0.1:8080]
  A -. optional instead of local inference .-> G[OpenAI-compatible upstream]
```

Settings, selected endpoint, API secret and chat history are stored in the browser's localStorage. Prompts still travel to the selected backend; search queries and visited pages reach third parties. Server jobs exist temporarily in memory, with bounded size and expiry. Infrastructure providers can observe traffic metadata. Browser storage is not encrypted by this app.

**Fast**, Huihui Qwen3 1.7B Abliterated v2 (`Q4_K_S`, 1.06 GB), loads on local boot and skips thinking for ordinary chat. Research still runs the thinking and tool stages. **Deep**, Huihui Qwen3 4B Thinking 2507 Abliterated (`i1-Q4_K_M`, 2.50 GB), stays on disk and is locked in the prompt menu by default. An authorized switch affects the shared endpoint; it unloads the old model first and restores it if the new model fails. Markdown headings, lists, tables and fenced code render as the answer streams. Abliteration does not guarantee quality or correctness; inspect the original retrieved sources.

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

The installer provisions the selected Fast weight and Deep on the server (3.56 GB total with the default quantization), verifies pinned hashes, compiles llama.cpp with at most two jobs, and installs Python/Chromium dependencies and cloudflared. `bash backend/install.sh --models-only` provisions weights without rebuilding; `FAST_MODEL_QUANTIZATION=Q5_K_M` restores the older Fast quantization on the next boot. The API owns one local llama-server process on loopback 8080, and the supervisor runs one FastAPI worker on 8000 with tunnel watchdogs. Logs are in `runtime/logs/`. Watchdogs do not override host suspension or exhausted resources.

Resource defaults: one decode thread, two batch threads, `--poll 0 --poll-batch 0`, a model budget of 105% of one core, context 4096, `--parallel 1`, q8_0 KV caches and flash attention. The model limiter does not cap the entire container. Fast uses `--load-mode none`; Deep uses `--load-mode dio` and releases model-file page cache to stay within the 4 GB target. See [the Altare benchmark](docs/STATUS.md#altare-cpu-tuning-and-live-markdown-2026-12-09) for measured results.

### Optional GPU upstream

Set `UPSTREAM_BASE_URL` (the API base including `/v1` if the provider requires it), `UPSTREAM_MODEL`, and `UPSTREAM_API_KEY` if the provider requires authentication. Restart the backend. It will use the provider's streamed `/chat/completions` endpoint and won't start the local llama process. Chat, Research and delivery still use the same OpenLens queue and WebSocket. Upstream health means the route is configured, not that a generation or its throughput has been verified. The speed depends on the provider and network. Unset the upstream variables and restart to return to local Fast.

Provider credentials stay on the server. Prompts, history and selected evidence go to the configured provider; check its data-handling terms before enabling file tools. Protect a shared paid upstream with `OPENLENS_API_SECRET` before exposing it publicly.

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
| `ENABLE_DEEP_MODEL`, `OPENLENS_MODEL_SWITCH_KEY` | Deep is disabled unless the flag is `1` and the valid admin key is supplied as `X-OpenLens-Model-Key` to `/models/switch`. The public chat never stores this key. |
| `UPSTREAM_BASE_URL`, `UPSTREAM_MODEL`, `UPSTREAM_API_KEY` | Optional server-side OpenAI-compatible inference instead of local llama-server. |
| `FAST_MODEL_QUANTIZATION` | `Q4_K_S` (default) or `Q5_K_M`, selected at boot. |
| `LLAMA_URL` | Inference URL for separately managed development servers. `backend/start.sh` uses loopback 8080. |
| `CORS_ORIGINS` | Comma-separated allowed browser origins |
| `MODEL_CPU_PERCENT`, `MODEL_THREADS`, `MODEL_BATCH_THREADS` | Model CPU budget (% of a core) and llama thread counts. Defaults: 105, 1, 2. Lower these on smaller hosts. |
| `MAX_JOBS`, `JOB_TTL` | Bounded queue capacity (max100), job expiry (max300s) |
| `MAX_CONVERSATION_MESSAGES` | Defaults to 20 messages (10 turns); configurable from 2 to 105. Start a new chat when the limit is reached. |
| `AGENT_WORKSPACE_DIR` | Optional curated, read-only server folder for Research file tools. Requires a dedicated runtime API secret. |
| `AGENT_CHROMIUM` | Set to `1` to permit a sandboxed, memory-gated Research fallback. Off by default. |

`.env.example` contains names and placeholders only. The scripts consume runtime environment variables; keep actual local `.env` outside deployment files.

## Research mode (Phase 2)

In the chat composer, turn on **Search** and **Read pages**, then check **Research**. Greetings and identity questions still go straight to chat, without search. The **Agent Activity** panel shows live tool activity, excerpts, and discovered links. **Thought process** displays native Qwen reasoning deltas separately from the answer; these are model output, not evidence. The preview is a read-only evidence viewer, not a mirrored desktop or interactive browser.

- **Take over** pauses at the next safe boundary. Pick a discovered page or file and choose **Read selected**, enter a steering instruction (up to 240 characters), or choose **Resume agent** or **Write answer**. Selected evidence gets priority in the answer prompt. Manual reads and time spent paused count toward the gather budget. **Stop** cancels the job and closes any active model stream.
- Qwen chooses up to three actions: search, read a supplied or discovered target, inspect a configured workspace, or finish when it has enough evidence. Search uses public web providers (up to five seconds), not a Wikipedia-only index. The planner can choose a non-first result or follow an extracted link. Invalid or timed-out decisions are reported and may trigger a bounded recovery; manual choices are labeled separately. Gather has a 95-second deadline on Fast and 130 seconds on Deep; synthesis gets up to 100 seconds. Tools get up to six seconds; when time runs out, the job uses evidence already gathered and retains partial answer tokens.
- The HTTP reader keeps the lead before relevant sections and extracts ranked lists and tables when available. Research reads promising pages when snippets only describe the requested facts, and ordinary Search with **Read pages** can read up to two thin hits in parallel. For a broad “what is trending?” request, Search with **Read pages** shows up to six verified entries directly, without a model paraphrase. If pages supply no ranking, it checks the public U.S. Google Trends feed in the same read budget; the title identifies the scope. If no entries can be verified, it says so once. Research search hits are **leads**, not citations.
- Research checks and pins public destinations on each HTTP hop without passing user cookies or credentials. Chromium is off by default and never starts under the Deep preset. If opted in on Fast, an otherwise unreadable HTML page can get one sandboxed attempt per job, only with at least 1 GiB of measured cgroup headroom and outside heavy load. It does not bypass access restrictions; a three-action job cannot exhaustively cover the web.
- File tools are off unless both `AGENT_WORKSPACE_DIR` and `API_SECRET` (or `OPENLENS_API_SECRET`) are configured. Use a separate directory with only shareable text files; do not point at a home directory, deployment tree, or secrets. Paths stay relative, no symlinks or writes, and a read returns at most 120 lines within the excerpt cap. Once file discovery or reading starts, that job cannot send further web searches or reads.

Research working notes, model thinking and previews are ephemeral. They are not added to `localStorage` or exports. Normal chat history still saves the final answer and citations, which may include quoted file content. Search queries still reach external providers.

Each preset uses a static system message across chat and Research. Evidence goes in an `<evidence>` block in the latest user turn; source-free chat sends the user's question unchanged. Fast uses an empty assistant thinking block for simple chat, leaving the user text clean. Research and complex chat stream a token-bounded `<think>` continuation, then reuse it for the answer or schema-constrained action. Deep always thinks. The pinned llama-server uses `--cache-prompt`; OpenLens trims by estimated size before verifying with the actual tokenizer at most twice.

The chat page loads discovery configuration once at startup. It refreshes that list only when it cannot verify the shared endpoint or has no endpoint to probe. A reachable backend with a warming model does not trigger rediscovery; a custom endpoint is never switched. CORS preflight responses advertise `Access-Control-Max-Age: 86400`; the origin policy is unchanged.

Chat opens a WebSocket first and paints incoming answer text on animation frames, rendering Markdown when the turn finishes. If the socket cannot connect, Quick Tunnels use short JSON event windows and other deployments can use SSE. Transport affects delivery, not the model's prefill or token generation time. See [deployment results and known limits](docs/STATUS.md).

## API contract

Optional `Authorization: Bearer <API_SECRET>` applies to HTTP job routes. The WebSocket checks the optional API secret in its first message, never in the URL. Health is public. See [backend reference](docs/BACKEND.md) for full implementation details.

`GET /health` returns readiness, queue information, and capability fields `agent_mode`, `websocket`, `event_polling`, and `max_conversation_messages`. It must not be read as a guarantee of future completion.

`POST /enqueue`:

```json
{"messages":[{"role":"user","content":"Compare the documentation for this topic"}],"use_browser":true,"deep_read":true,"agent_mode":true,"temperature":0.2,"client_id":"browser-uuid"}
```

Response:

```json
{"job_id":"opaque-ticket","status":"queued","position":1,"estimated_wait_sec":35,"heavy_load":false,"agent_mode":true,"websocket":true,"event_polling":true}
```

`WS /ws/{job_id}` exchanges `{"type":"auth","key":""}` (send the optional API secret as `key`), `{"type":"ready"}` from the server, and `{"type":"start"}` from the client. After `start`, the socket receives job events as individual JSON messages. Closing a claimed socket cancels unfinished work; switch transports only before claiming the ticket.

`GET /stream/{job_id}` responds as `text/event-stream`, with each frame `data: <JSON>\n\n`:

```json
{"type":"queue","position":3,"eta_sec":105,"heavy_load":true}
{"type":"status","message":"Reading top web pages with Chromium..."}
{"type":"sources","sources":[{"index":1,"title":"Source title","url":"https://example.com"}]}
{"type":"token","content":"word "}
{"type":"done"}
{"type":"error","message":"A useful failure description"}
```

The stream opens with a keepalive comment; queue/status heartbeat frames continue every three seconds when idle. With `event_polling` in the ticket, clients can instead request successive `GET /events/{job_id}` JSON windows until `closed` is true. Use only one transport per ticket. `DELETE /jobs/{job_id}` cancels work. Errors are explicit; there is no fabricated model-answer fallback. Requests are bounded, client duplicates rejected and completed jobs cleaned up. Capacity is not a promise that 100 simultaneous people can obtain fast responses on one CPU.

`POST /models/switch` accepts `{"model":"fast"}` or `{"model":"smart"}` when no request is active or queued. It returns `202` while loading; check `/health` for `model_id`, `model_loading`, and `model_ready`. It rejects enqueueing during a model transition.

Research adds `status` and native `thinking` frames (`content`, `phase`, and planning `step`), `workspace` frames with excerpts and discovered targets, and `control` frames for takeover state. `agent_mode` defaults to `false`; the enqueue response reports whether Research runs for that job. `POST /jobs/{job_id}/control` accepts `pause`, `read` (with a discovered `target`), `steer` (with `instruction`), `resume`, or `finish`. Reads and steering require a paused boundary. Research emits `sources` after the final token stream, with relative `path` and line numbers instead of `url` for file citations.

## Validation

```sh
python3 -m venv .venv
. .venv/bin/activate
pip install -r backend/requirements.txt pytest pytest-asyncio
python -m pytest tests -q
python -m py_compile backend/server.py backend/research.py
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
