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
| `MAX_CONVERSATION_MESSAGES` | Defaults to 20 messages (10 turns); configurable from 2 to 105. Start a new chat when the limit is reached. |
| `AGENT_WORKSPACE_DIR` | Optional curated, read-only server folder for Research file tools. Requires a dedicated runtime API secret. |
| `AGENT_CHROMIUM` | Set to `1` to permit a sandboxed, memory-gated Research fallback. Off by default. |

`.env.example` contains names and placeholders only. The scripts consume runtime environment variables; keep actual local `.env` outside deployment files.

## Research mode (Phase 1)

In the chat composer, turn on **Search** and **Read pages**, then check **Research**. Normal chat and simple greetings keep the direct path. The **Agent Activity** panel shows live tool activity, excerpts, and discovered links. **Decision notes** are short summaries from an optional model decision, not a private scratchpad. The preview is a read-only evidence viewer, not a mirrored desktop or interactive browser.

- **Take over** pauses at the next safe boundary. Pick a discovered page or file and choose **Read selected**, enter a steering instruction (up to 240 characters), or choose **Resume agent** or **Write answer**. Selected evidence gets priority in the answer prompt. Manual reads and time spent paused count toward the gather budget. **Stop** cancels the job and closes any active model stream.
- The single FIFO worker opens a pasted URL directly over HTTP. Without a URL, it searches (at most five seconds) and opens the first result. It can ask the model for one follow-up decision (schema-constrained, up to 64 output tokens and 13 seconds). Gather has a 32-second limit; page tools get at most six seconds. Synthesis uses a compact prompt and has up to 60 seconds. Deadline handling keeps partial answer tokens or shows labelled excerpts if nothing streamed. Normal requests can still wait behind Research.
- The page reader tries bounded HTTP first, extracts article text and tables, and ranks relevant excerpts (up to 1,500 characters). It collects up to ten internal links and resolves GitHub blob URLs to their raw file counterparts. Search hits are **leads**, not citations. Final source chips list read and cited pages or file ranges. If the model omits all citations, separately labelled excerpts carry their own citations rather than attributing the uncited synthesis to a source.
- Research checks and pins public destinations on each HTTP hop without passing user cookies or credentials. Chromium is off by default. If opted in, an otherwise unreadable HTML page can get one sandboxed attempt per job, only with at least 1 GiB of measured cgroup headroom under the 4 GiB cap and outside heavy load. It does not bypass access restrictions. Keep network egress controls in place on an exposed backend.
- File tools are off unless both `AGENT_WORKSPACE_DIR` and `API_SECRET` (or `OPENLENS_API_SECRET`) are configured. Use a separate directory with only shareable text files; do not point at a home directory, deployment tree, or secrets. Paths stay relative, no symlinks or writes, and a read returns at most 120 lines within the excerpt cap. Once file discovery or reading starts, that job cannot send further web searches or reads.

Research working notes and previews are ephemeral. They are not added to `localStorage` or exports. Normal chat history still saves the final answer and citations, which may include quoted file content. Search queries still reach external providers. Persistent memory is not part of Phase 1.

The pre-deploy performance pass keeps one fixed system message across chat and Research decisions, followed by conversation history and a separate context message just before the latest question. It estimates prompt size at 3.5 characters per token, then verifies with the actual tokenizer once or, on overflow, twice. The pinned llama-server explicitly uses `--cache-prompt` for common-prefix reuse; `--cache-reuse` KV shifting is not enabled. The model, single thread/slot, and CPU limiter settings are unchanged.

The chat page loads discovery configuration once at startup. It refreshes that list only when it cannot verify the shared endpoint or has no endpoint to probe. A reachable backend with a warming model does not trigger rediscovery; a custom endpoint is never switched. CORS preflight responses advertise `Access-Control-Max-Age: 86400`; the origin policy is unchanged.

Cloudflare Quick Tunnels do not support native SSE reliably. The shared chat uses short JSON event windows on Quick Tunnels when the backend advertises them; SSE remains available on a compatible proxy or direct connection. See [deployment results and known limits](docs/STATUS.md).

## API contract

Optional `Authorization: Bearer <API_SECRET>` applies to enqueue, both event transports, research control and cancellation. Health is public. See [backend reference](docs/BACKEND.md) for full implementation details.

`GET /health` returns readiness, queue information, and capability fields `agent_mode`, `event_polling`, and `max_conversation_messages`. It must not be read as a guarantee of future completion.

`POST /enqueue`:

```json
{"messages":[{"role":"user","content":"Compare the documentation for this topic"}],"use_browser":true,"deep_read":true,"agent_mode":true,"temperature":0.2,"client_id":"browser-uuid"}
```

Response:

```json
{"job_id":"opaque-ticket","status":"queued","position":1,"estimated_wait_sec":35,"heavy_load":false,"agent_mode":true}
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

The stream opens with a keepalive comment; queue/status heartbeat frames continue every three seconds when idle. With `event_polling` in the ticket, clients can instead request successive `GET /events/{job_id}` JSON windows until `closed` is true. Use only one transport per ticket. `DELETE /jobs/{job_id}` cancels work. Errors are explicit; there is no fabricated model-answer fallback. Requests are bounded, client duplicates rejected and completed jobs cleaned up. Capacity is not a promise that 100 simultaneous people can obtain fast responses on one CPU.

Research adds `status` frames with `phase: "agent"`, `thinking` frames with a short `summary`, `workspace` frames with excerpts and discovered targets, and `control` frames for takeover state. `agent_mode` defaults to `false`; the enqueue response reports whether Research runs for that job. `POST /jobs/{job_id}/control` accepts `pause`, `read` (with a discovered `target`), `steer` (with `instruction`), `resume`, or `finish` as the `action`. Reads and steering require a paused boundary. Research emits `sources` after the final token stream, with relative `path` and line numbers instead of `url` for file citations.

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
