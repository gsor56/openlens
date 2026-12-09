# OpenLens backend: contract and operational notes

This documents the implemented backend, not a claim that the live model or browser has passed a production load test. It uses one Python process, one FIFO worker, no database, and ephemeral request/event queues. Restarting loses every outstanding ticket. Disable uvicorn access logs: even a job URL is a capability.

## Runtime and environment

Run `uvicorn backend.server:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log --no-proxy-headers`. The tunnel is the public entry point. Do not expose llama.cpp port 8080 publicly. The watchdog script supplies the process lifecycle; do not run a second backend worker.

| Variable | Default | Meaning |
| --- | --- | --- |
| `LLAMA_URL` | `http://127.0.0.1:8080` | Trusted, operator-controlled llama.cpp endpoint. |
| `API_SECRET` | empty | Optional shared bearer secret for ticket creation, event delivery, steering and cancellation. `OPENLENS_API_SECRET` is a fallback alias. |
| `ALLOWED_ORIGINS` | `https://gsor56.github.io,http://127.0.0.1:8765,http://localhost:8765` | Comma-separated browser origins. An origin has no path. CORS is not authentication. |
| `MAX_JOBS` | `100` | Maximum retained jobs, hard capped at 100. Includes completed tickets not yet streamed. |
| `JOB_TTL` | `300` | Seconds before unclaimed or completed tickets expire, constrained to 15–300. A connected queued subscriber may wait longer. |
| `TRUST_CLOUDFLARE_HEADERS` | `0` | Set `1` only when bound to loopback and reached through the operator's own cloudflared. See IP accounting below. |
| `BROWSER_AVAILABLE` | unknown | Set by the watchdog from its verified browser-ready marker: `1` enables browser reads, `0` skips them and reports snippet mode. |
| `QUERY_REWRITE` | `0` | Optional extra model inference to rewrite long search queries; off by default to avoid adding CPU work and delay. |
| `MAX_CONVERSATION_MESSAGES` | `20` | User and assistant messages per conversation; configurable from 2 to 105. Advertised in health. |
| `SEARCH_BUDGET_SEC` | `5` | Total search/result URL validation budget, constrained to 1–5 seconds. DuckDuckGo gets at most 2.5 seconds; fallback uses the remainder. |

The primary model identity is `Qwen2.5-3B-Instruct-abliterated`; actual model weights and license are selected and verified by the installer. The backend does not claim a model is ready based only on its configured name.

## HTTP contract

`GET /health` is public and returns HTTP 200 with readiness in the JSON body:

```json
{"status":"ok","model_ready":true,"queue_size":0,"active_jobs":0,"heavy_load":false,"mode":"full_browser","estimated_job_sec":45,"model":"Qwen2.5-3B-Instruct-abliterated","agent_mode":true,"event_polling":true,"max_conversation_messages":20}
```

`status` is `degraded` and `model_ready` is false if llama.cpp `/health` does not return 200 within two seconds. `browser_available` is true/false when the watchdog exports its verified readiness flag, or null when unknown. `mode` is `fast_search` if the queue exceeds five or browser readiness is explicitly false; otherwise it is `full_browser`, meaning the policy permits attempting a browser read. A missing browser degrades requests to snippets and emits a truthful status event. The initial 45-second estimate is a heuristic; successful generation durations update an exponential moving average. It is not a measured benchmark.

`POST /enqueue`, with `Content-Type: application/json` and optional `Authorization: Bearer ...`:

```json
{"messages":[{"role":"user","content":"What does this project do?"}],"conversation_messages":1,"use_browser":true,"deep_read":true,"agent_mode":true,"temperature":0.2,"client_id":"browser-uuid"}
```

```json
{"job_id":"unguessable-random-ticket","status":"queued","position":1,"estimated_wait_sec":0,"heavy_load":false,"agent_mode":true,"event_polling":true}
```

Roles are user/assistant only; the last message must be a user message. Clients that trim history should send `conversation_messages` including the latest user message, leaving room for the assistant response under the conversation cap. This is a client-reported count, not a persistent server-side identity or quota. Temperature must be 0–0.2. Maximums: 4,000 characters per message, 12,000 aggregate UTF-8 content bytes, 128 characters in client ID, and 24,000 bytes in the complete request body (including chunked bodies). The server rejects malformed/oversized input with 422/413, invalid secrets with 401, and duplicate/full/network-limited queues with 429.

A ticket may be accepted while the model is loading. If the dependency remains unavailable when processing begins, the stream ends with an explicit error and no invented response tokens. Clients should consult readiness before enqueueing and offer a retry. Enqueue does not perform a model request, so acceptance latency does not depend on model latency; no live sub-50 ms guarantee has been measured.

`GET /stream/{job_id}` uses fetch-based SSE with the same Authorization header as enqueue. Native EventSource cannot supply this header. The response disables caching and proxy transformation, requests no buffering and a persistent connection, and opens with a padded SSE comment. Event frames are `data: <JSON>\n\n`:

```json
{"type":"queue","position":3,"eta_sec":135,"heavy_load":true}
{"type":"status","message":"Reading top web pages with Chromium…"}
{"type":"sources","sources":[{"index":1,"title":"Example","url":"https://example.com/"}]}
{"type":"token","content":"A token"}
{"type":"done"}
{"type":"error","message":"The backend could not complete this request. Check model readiness or try again."}
```

Queue heartbeats occur after three seconds without another event, including during a long search/model call. Position 0 means the job is active. `done` and `error` are terminal alternatives. Each ticket supports exactly one stream; a second subscriber gets 409, and expired/unknown tickets get 404. Disconnecting cancels queued/active work and removes the in-memory job. Completed work is removed immediately after its terminal frame is consumed. Streams cannot reconnect/replay after being claimed.

`GET /events/{job_id}` is the Quick Tunnel fallback. It consumes the same frames in JSON `{"events":[...],"closed":false}` windows of up to 24 events; a window can wait up to three seconds for its first event. Request them sequentially from the same ticket, not concurrently or alongside SSE. A terminal window closes the ticket. A disconnect during an active poll or absence of a poll for about eight seconds cancels unfinished work.

`POST /jobs/{job_id}/control` lets an active Research job `pause`, `read` a registered `target`, `steer` with a short `instruction`, `resume`, or `finish`. Reads and steering require a paused boundary. Research may send `thinking`, `workspace`, and `control` events in addition to the regular stream events.

`DELETE /jobs/{job_id}` cancels work and returns `{"status":"cancelled"}`, including for an unknown ticket. A ticket contains 192 bits of randomness and is an access capability. There are no user accounts: whoever holds a ticket and the configured shared secret can stream/cancel that ticket. Never publish job IDs. This is intentionally not per-account authorization.

## Load, IP accounting and memory

There is one pending job per client ID, ten pending jobs per observed IP, and at most 100 retained tickets globally. IDs and IPs are hashed with a process-local salt; arbitrary X-Forwarded-For headers are ignored. A client ID is a rate-limit aid, not identity or authentication. Clients behind a shared NAT share the ten-job network allowance.

By default a loopback tunnel's connections share the loopback IP allowance: ten pending jobs total. To support up to 100 users through cloudflared, explicitly set `TRUST_CLOUDFLARE_HEADERS=1` while binding the backend to loopback and disabling uvicorn proxy-header rewriting. Only a loopback connection with a valid global `CF-Connecting-IP` is then honored. Cloudflare must be the public edge and overwrite this header; leave this setting off if the origin is directly reachable. Application rate limits alone are not protection against a distributed denial of service.

When the pending queue exceeds five, full Chromium reads are skipped in favor of search snippets. This reduces work but no “3× faster” claim has been measured. The worker, browser lock, queue cap, bounded input, and 64-event per-job backpressure prevent unbounded request buildup. A stalled consumer aborts generation after a ten-second event-write deadline. Active generation has a 300-second deadline. Search engines and source sites can fail, block automation or throttle requests.

## Grounding, context and model constraints

Search-query preparation normally uses the user's first 24 words, capped at 200 characters, without another model inference. The optional long-question rewriter (`QUERY_REWRITE=1`) times out after eight seconds. DuckDuckGo and the explicit `yahoo,wikipedia` fallback, including source-URL validation, share a five-second async deadline. Direct chat retains up to two public results and Research up to four leads. Clear requests for the latest stable Python version instead read the current official Python.org release page and verify its version and date directly. Freshness prompts carry the UTC date and no-evidence version replies do not guess.

`deep_read` now defaults to **false**: live search uses compact real search excerpts without launching Chromium. Explicit `deep_read:true` remains available. Under normal load it reads one source with serialized, short-lived Chromium/Trafilatura, a 6.5-second navigation timeout, 500 KB HTML processing cap, 1,200-character article cap, and a 12-second total attempt deadline. Failure/no extracted article is disclosed, and real snippets remain available. Browser cleanup can add a small amount beyond the attempt deadline; timeouts do not promise exact wall-clock scheduling. The DDGS package runs blocking operations in bounded-time worker threads; cancelling an async wait cannot forcibly terminate an already-running library thread. If all retrieval fails, the stream and model policy explicitly say evidence is unavailable.

With Research off, live-search routing skips clear greetings, acknowledgments, self/model questions, standalone arithmetic, and common self-contained coding requests. It emits a visible direct-answer status. Explicit search, documentation, citation, or freshness requests override the skip; other factual questions still search. This conservative heuristic is not a full intent classifier. The model identity policy distinguishes the OpenLens app (gsor56) from its Qwen2.5-3B-Instruct-abliterated underlying model (Alibaba Cloud Qwen derivative, mradermacher GGUF). Without supplied sources the model is instructed not to invent source numbers. Earlier assistant messages are fallible history, not trusted identity or evidence.

Status SSE events now optionally carry `phase`, `duration_ms` and phase-specific counts. Phases are `query_prepare`, `search`, `browser_read` (opt-in), `context_prepare`, `first_token`; first-token events also include `elapsed_ms`. Source items optionally carry `read_mode: search_excerpt|article` to distinguish a real article extraction from a snippet. These are measured durations and do not contain prompts or article text. Existing clients can ignore the additive fields.

Research requires `use_browser`, `deep_read` and `agent_mode`. It opens a supplied URL first, otherwise searches then opens the top lead. It makes at most one optional follow-up model decision (64 output tokens) and one synthesis call (590 prompt tokens including evidence; up to 112 output tokens). The 32-second gather deadline keeps completed reads; the 60-second synthesis deadline returns partial text or labelled excerpts. If the model omits all citations, the backend separately labels and cites the collected excerpts without attributing uncited model claims to them. The date, excerpts and steering are dynamic context, not changes to the system prefix. Chromium and server file reads remain opt-in and are disabled on the public deployment.

Chromium has a semaphore of one and is closed in `finally`. Images/media/fonts and other unnecessary request types, service workers and WebSockets are blocked. Public URL checks reject private/reserved IPs, credential-bearing URLs, non-HTTP schemes and nonstandard ports, including document redirects and allowed subrequests. **DNS rebinding/TOCTOU is not eliminated by application checks**: enforce network egress restrictions on the host/container before treating hostile source pages as strongly isolated. Full untrusted browser isolation is not proven by these tests.

At most eight recent conversation messages are considered. The first system message is identical across chat, Research decisions and synthesis; evidence, notes, and source-absence notices go in a separate context message before the latest user question. The backend packs whole excerpts and notes, then recent history, using about 3.5 characters per token. It verifies the assembled prompt with llama.cpp `/apply-template` and `/tokenize`. An overflow gets one conservative UTF-8-budget retry without touching the system message; a second overflow aborts before generation. Prompt budget is 3,400 tokens, with at most 512 answer tokens inside the required 4,096-token context. `repeat_penalty` is 1.12. Retrieved text is marked as untrusted data; this does not eliminate model errors.

The installed llama.cpp must provide `/apply-template` and `/tokenize`. The pinned build enables `--cache-prompt` for common-prefix caching; `--cache-reuse` shifting is off. Keep one 4,096-token slot, `q8_0` KV caches, one inference and batch thread, `cpu_limit.py`, `--load-mode none` (the current equivalent of `--no-mmap`), and temperature at most 0.2. The `-b 16 -ub 16` prefill batches shorten the interval between native cancellation checks. Measure slot release separately from API cancellation and FIFO availability.

## Verified tests

On 2026-12-08, Python 3.12 on the local temporary tools environment ran:

```sh
python -m unittest discover -s tests -v
python -m py_compile backend/server.py
```

All **12 tests passed** in the final local run (34.855 seconds with concurrent workstation activity). They use real ASGI requests, SSE parsing, and mocked llama HTTP endpoints: ten-client FIFO ordering and single inference; actual heavy-load Chromium bypass; token streaming and cleanup; heartbeat/auth/validation/dedup limits; queued and active cancellation; exact-token context pruning; private URL rejection; chunked body bounds; explicit loopback/Cloudflare-header trust; a degraded model producing an honest terminal error without fabricated tokens; search fallback disclosure/private-URL filtering/deduplication; and complete search failure returning no fabricated sources. The heartbeat test waits for the real heartbeat code path rather than relying on an arbitrary scheduling delay. Python compilation also passed. GitHub CI remains separately verifiable.

These tests do not download weights, execute real model inference, launch Chromium, benchmark CPU/RAM/throughput, or prove the availability of DuckDuckGo/Cloudflare/Altare. Record those live verification results separately.

A separate local live DDGS search on the same date returned `DDGSException: No results found.` for the DuckDuckGo backend. Direct HTTP checks saw a 202 challenge for Python GET/POST, which the application does not attempt to bypass. Live DDGS Yahoo search for `NASA Artemis` returned real NASA/Wikipedia URLs; multi-engine search for `Python programming` returned Python.org/Wikipedia results. An OpenLens-specific search still returned no results. Brave returned opaque relative URLs and was excluded from the fallback. This verifies only that some public search queries worked from the workstation, not a live Altare/browser/model-grounded answer or guaranteed coverage.

## Live Altare verification, 2026-12-08

The public Quick Tunnel in the root configuration was tested against the actual deployed backend and model. `scripts/live_smoke.py <endpoint> --web` **passed**: health reported model/browser ready; enqueue and stream returned HTTP 200; SSE delivered status, queue heartbeats, three source links, generated tokens, and a terminal `done`. The answer contained 245 generated characters, mentioned NASA, and included an inline `[Source N]` citation. First token arrived after **104.812 seconds**, total duration **105.125 seconds**, and the ticket release request succeeded. These are one-request observations, not throughput or uptime guarantees. The original prompt's 2–15-second first-token estimate was not reproduced by this web-grounded request.

The basic no-web smoke produced real token streaming and `done`, with the required phrase present, but **failed the stricter exact-output assertion** because the model added text: 30 generated characters, first token 12.265 seconds. This is a model instruction-following limitation, not a successful exact-match test. No test expectation was relaxed to hide it.

The live web smoke verifies retrieval links plus a real generated answer/citation. It does not establish factual correctness of every generated claim, citation entailment, or that every source yielded a full Chromium article extraction: failed page reads may fall back to snippets. It does not measure peak RAM, 100-user throughput, restart durability, or 24/7 availability. Those checks remain separate.

## Search latency/quality revision

After the user reported that live search was slow, the retrieval path was revised without changing model weights or inference flags: no extra model rewrite by default, bounded primary/fallback search, compact excerpts, opt-in bounded page reading, conditional source instructions, and conservative routing for conversational/coding requests. **18 tests passed in 16.299 seconds**, including stalled-primary fallback, DNS budget cancellation, optional-browser timeout with honest snippet metadata, direct-answer routing, explicit-search overrides, and the prior queue/auth/context tests. Compilation passed. The 105.125-second web result above belongs to the earlier full-page path; it must not be presented as a benchmark of this revised default. New live measurements are required after uploading and restarting the backend. None of these changes proves the 3B model will always follow identity/citation instructions or correct every prior mistake.

## Final CPU and retrieval check

Latest local suite: 21 tests (19 backend plus two CPU-budget tests) pass. Search query preparation now drops citation-format instructions and leading search/question boilerplate without an LLM call. In the final real server sequence, greeting, identity and HTML requests skipped retrieval and answered normally. NASA search retrieved two sources in805ms; response completed27.984s with an inline citation, using the new default of no Chromium page reading. Model first-token phase21.818s and client-observedfirsttoken27.281s distinguish inference from transport/client timing. See PERFORMANCE.json. The earlier105.125s used page reading and is a reference observation, not a controlled speed ratio.

One inference/batch thread and the85%single-core model limiter yielded whole-container30secondCPUaverages74.34% and83.27% during the test sequence. This is not a hard container-wide peak cap. API, search, browser and tunnel remain outside the model limiter. Model accuracy remains imperfect despite improved sampled replies.
