# OpenLens backend contract

GitHub Pages uses public discovery to reach a single FastAPI process on Altare. A single queue coordinator dispatches runnable jobs in queue order, with one Fast slot, a bounded hosted pool, and serialized retrieval and tool use. Requests, leases, presence and event buffers are in RAM; restarting discards them. No server-side conversation database or persistent cross-chat memory exists. Do not log job URLs or secrets.

## Readiness and Routing

- `GET /health` is public. HTTP 200 means the router answered; check `status` and `model_ready` separately. `default_model` is the configured preference (normally `qwen4-35b-a3b`); `model_id` and each job's `model_route` report the actual route. `models` reports readiness and capability. `nvidia.checked_on` dates a catalog probe, not a continuous heartbeat. `routing` includes hosted slot, RPM, coding and Research output limits. `python_tool` requires the Linux isolation probe to pass.

To select a hosted model, send its ready `models[].id`, e.g. `model: "nvidia:nvidia/nemotron-3.5-bolt-e4b"`. Unknown ids are rejected; specialized and unavailable entries cannot be enqueued as chat. A provider 429 cools down shared routes; 404 does not mean deprecated. The token and raw provider errors stay on the router.

Hosted coding uses a 4,096-token output allowance (configurable to 8,192), independent of the local Fast context. Plain coding does not offer tools. The router distinguishes a completed answer from a length stop, an unsolicited tool call, and an empty or promise-only coding reply. It can request one continuation from the same model; it does not execute unsolicited tools or retry filtered responses. Every attempt passes through the shared RPM/day limiter. A transient 5xx before output can be retried once; Retry-After and cancellation are honored. `status.phase` values include `provider_wait`, `provider_resume`, `provider_retry`, `continuation`, and `completion` with the normalized finish reason. A transport error or incomplete final artifact is not reported as a successful answer.

Hosted Research opens a supplied URL without spending a planner call. A planner-only failure does not disable the synthesis route. The final answer has its own 4,096-token allowance; excerpts shown when synthesis fails or omits citations are labeled separately from model-attributed claims. `sources` contains the actual source metadata; a `done` event alone does not prove that a model wrote a cited summary.
- `POST /enqueue` accepts `qwen4-35b-a3b`, `qwen3-30b-a3b`, `gpu` (alias for `DEFAULT_GPU_MODEL`), and `fast` in addition to the hosted catalog. Only an exact GPU identity can satisfy that selection. A pending preference uses Fast or the configured default upstream; a lost GPU can retry locally only before answer output begins. There is no 4B switch route.
- `auto_route: true` opts into compatible fallback when the selected route is busy and the count of active plus queued jobs reaches `AUTO_LOAD_THRESHOLD` (default `3`, range `2–10`). `HOSTED_SLOTS` defaults to `3` (range `1–4`), also limited to one job per model. This measures OpenLens slots, not provider queues. The ticket's `model_id` is the initial route; the definitive `status` frame with `phase: "model_route"` names the active model and gives `auto_routed`, `requested_model` and `capability`.
- `POST /enqueue` and ticket/job routes accept an optional bearer secret (`API_SECRET` or `OPENLENS_API_SECRET`). The WebSocket authenticates in its first frame, not in the URL. CORS advertises `max_age=86400`; `CORS_ORIGINS` (or `ALLOWED_ORIGINS`) lists exact origins. Neither origin checks nor public presence prove user identity.

```json
{"messages":[{"role":"user","content":"Inspect the Architecture Hub"}],"model":"gpu","conversation_messages":1,"use_browser":true,"deep_read":true,"agent_mode":true,"client_id":"browser-uuid","temperature":0.2}
```

```json
{"job_id":"opaque-ticket","status":"queued","position":1,"estimated_wait_sec":0,"agent_mode":true,"websocket":true,"event_polling":true,"model_id":"fast"}
```

The latest message must be a user message. Roles are user and assistant; temperature is 0–0.2 for the non-thinking path. Client-reported `conversation_messages` includes the pending user turn and is not a durable identity or quota. Default conversation cap is 20, configurable from 2 to 105. Maximums include 4,000 characters per message, 12,000 aggregate UTF-8 content bytes and 24,000 request bytes including chunked bodies. Queue entries are bounded and expire; duplicate requests and excess per-IP work receive 429. Behind the bundled loopback Cloudflare tunnel only, `TRUST_CLOUDFLARE_HEADERS=1` lets the router count work by visitor IP.

## Job Stream and Steering

Use `/ws/{job_id}` first. Send `{"type":"auth","key":""}`, wait for `{"type":"ready"}`, then send `{"type":"start"}` to claim the stream. Do not attach multiple transports after claim. Before claim, use `GET /stream/{job_id}` or the cursor-based `GET /events/{job_id}` fallback if WebSocket cannot connect. SSE emits an initial keepalive and disables response transformations/buffering where supported; edge buffering can still occur. A claimed WebSocket disconnect or `DELETE /jobs/{job_id}` cancels the active task and closes its model stream.

```json
{"type":"status","phase":"agent","message":"Writing answer…"}
{"type":"thinking","phase":"planning","step":2,"content":"..."}
{"type":"token","content":"The router owns the queue. "}
{"type":"sources","sources":[{"index":1,"title":"Architecture Hub","url":"https://gsor56.github.io/openlens/architecture/"}]}
{"type":"done"}
```

`workspace` events advertise inspected sources and discovered targets. `POST /jobs/{job_id}/control` accepts `pause`, `read` (with `target`), `steer` (with `instruction`), `resume`, or `finish`. Reads and steering are accepted while paused; the current bounded tool or model step reaches a safe boundary first. Source events may include scoped file paths and line ranges instead of URLs. Synthesis can preserve partial output or provide explicitly labeled evidence if generation times out.

## Image Outputs

A clear image request such as `/image a prism` or an explicit image model runs only a verified image route. If none is ready the router returns HTTP 503 instead of synthesizing text. Image generation sends only the latest prompt and does not enable Research or Python for that job. Auto switches only between compatible routes. Success emits `{"type":"image","artifact_id":"opaque-id","media_type":"image/png","expires_in_sec":300}` followed by `done`. Fetch the image from `/artifacts/{artifact_id}` using the same bearer configuration. PNG/JPEG artifacts are capped at 2 MiB each, with a 16 MiB store, a five-minute TTL, and `Cache-Control: no-store`. There is no persistent image database.

## Retrieval and Python

Research needs `use_browser`, `deep_read` and `agent_mode`. The model chooses up to three actions from schema-constrained options. Search is capped at five seconds overall. A reader opens public URLs by HTTP first, extracts the lead and relevant chunks and keeps a few clean links. Thin snippets must lead to a read before synthesis when a useful page is available. Public URL targets reject credentials/private ranges and pin HTTP to the checked DNS address. Optional Chromium is serialized and remains disabled for public Research; use network egress controls as defense in depth. Server file tools require an explicit `AGENT_WORKSPACE_DIR`, use a resolved read-only scope, and should stay off on a shared router.

Source-free direct chat does not fake a context wrapper. With retrieved evidence, the question is wrapped with grounded excerpts in the latest user turn; the static system message stays first. Local Fast uses bounded context and llama.cpp's prefix cache. Optional remote OpenAI-compatible providers can lack JSON schema enforcement or reasoning deltas; unsupported capabilities are reported/degraded without invented thoughts. Ask users to verify model answers in originals.

`use_python: true` allows short, model-selected offline Python work when `ENABLE_PYTHON_SANDBOX=1` and the Linux probe succeeds. At most three runs per message. Bubblewrap namespaces, seccomp, memory limits, a temporary filesystem, and a stripped environment isolate it from the router. Code is capped at 2,400 bytes, execution at 10 seconds with 512 MiB address space, and merged output at 8 KiB. No isolation means no execution; a Windows subprocess fixture is not an isolation test. Results are task data, not persistent memory.

## Presence and GPU Lifecycle

`/ws/presence` has its own exact-origin check and bounded subscriber pool. Send `hello` then periodic `heartbeat` frames; the server responds with `pong` and aggregate `presence` snapshots. No session identifiers are broadcast.

```json
{"type":"hello","session_id":"random-per-page-session-id","page":"chat","visible":true,"webdriver":false,"interacted":true}
```

| Route | Contract |
| --- | --- |
| `GET /api/live/stats` | Public snapshot: `active_humans`, `pages`, `gpu`, `router`, and `heartbeat_sec` |
| `GET /api/gpu/status` | Public GPU state, configured wake availability, boot/uptime/idle seconds and cooldown, no tunnel URL |
| `POST /api/gpu/wake` | `{"session_id":"...","model":"qwen4-35b-a3b"}` (model optional); requires current verified presence or configured operator authorization |
| `POST /api/gpu/register` | `{"url":"https://....trycloudflare.com","model":"qwen3-30b-a3b","worker_api_key":"..."}` with `X-Wake-Token` for unattended runs or `X-GPU-Secret` for manual runs. Checks model inventory, health and authenticated inference before returning a lease. |
| `POST /api/gpu/unregister` | `{"lease":"..."}` with the worker's Bearer key (or the manual pairing secret). An old lease cannot remove a new worker. |

Clients send heartbeats every 15 seconds; the server drops stale sessions after 35 seconds. Six continuous seconds of visible, interacted, non-WebDriver presence can trigger prewarm. This is a heuristic, not authentication. One lock and a 180-second cooldown prevent ordinary duplicate pushes. Altare holds only a digest of the 600-second, model-bound wake token. Successful registration consumes it under the lock; expired and replayed grants are rejected. Both datasets attach to the private revision, but the worker loads only the selected model and generates its own inference key. The key authorizes the WebSocket relay and is never sent to the browser. With no humans or inference for 15 minutes the worker unregisters and stops its children. The router health-checks the lease and falls back on failure. The 90-second boot estimate is not a guarantee.

## Deployment Limits

Keep one uvicorn process, one queue worker and one Fast llama-server slot. The pinned local defaults are Q4_K_S, one decode thread, two batch threads, CPU polling off, a 105% model budget, 4,096 context and q8_0 KV. Both GPU GGUFs and CUDA binaries stay on Kaggle, not Altare. Keep `KAGGLE_AUTO_WAKE=0` during first checks or on a public deployment without quota controls. Exact measurements, fixture scope and unverified prerequisites are in [STATUS.md](STATUS.md).
