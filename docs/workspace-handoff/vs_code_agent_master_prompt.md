# Master Build Prompt — Private Web-Grounded 3B AI Platform (1-Hour Parallel Subagent Sprint)

## Objective & Timebox

Build a complete, production-ready, MIT-licensed open-source repository for a **private, uncensored, browser-grounded 3B AI chatbot** hosted statically on **GitHub Pages (`github.io`)** and backed by a **4 GB RAM / 1.25 vCPU Intel Xeon / 20 GB Disk / No-GPU Altare free server**.

* **Target Completion Time:** 60 minutes.

* **Execution Strategy:** Immediately **fan out into 2 parallel subagent pairs** (4 subagents total) after scaffolding the shared API contract below. Do not work sequentially where work can be parallelized.

* **Zero-Database Rule:** All user chat histories, system prompt settings, and server endpoint URLs MUST live strictly in browser `localStorage`. No backend database is allowed.

* **License:** MIT License (`LICENSE` in root). Never commit model weights to Git; download them at install time via script.

## Phase 0: Shared Contract (Agree First — Minutes 0–5)

Before fanning out, lock this exact repository layout and API schema so UI and Backend integrate cleanly on the first try:

```
repo-root/
├── index.html                    # Ladybird-inspired landing page (GitHub Pages entry)
├── chat.html                     # Full ChatGPT/Gemini-style private chat workspace
├── architecture.html             # System architecture, 4 GB RAM budget, & Altare setup guide
├── config.json                   # Auto-discovered default backend endpoint(s)
├── assets/
│   ├── css/style.css             # Shared design tokens & typography
│   └── screenshots/              # Real Playwright-captured UI screenshots embedded across pages
├── scripts/
│   └── capture_screenshots.py    # Automated Playwright screenshot & visual QA script
├── backend/
│   ├── install.sh                # One-command Altare VPS installer (llama.cpp + Playwright + cloudflared)
│   ├── start.sh                  # 24/7 container-safe watchdog loop (no systemd required)
│   ├── server.py                 # FastAPI async queue, SSE streamer, & Playwright web-grounding engine
│   └── requirements.txt
├── LICENSE                       # MIT License
└── README.md                     # Docs, screenshots, wait-time benchmarks, & scaling roadmap

```

### Shared Backend API Contract

1. **`GET /health`** → `{"status": "ok", "queue_size": 0, "active_jobs": 0, "heavy_load": false, "mode": "full_browser" | "fast_search"}`

2. **`POST /enqueue`** (Headers: optional `Authorization: Bearer <API_SECRET>`)

   * Body: `{"messages": [{"role": "user"|"assistant", "content": "..."}], "use_browser": true, "deep_read": true, "temperature": 0.2, "client_id": "uuid"}`

   * Immediate response (<50 ms): `{"job_id": "abc123", "status": "queued", "position": 1, "estimated_wait_sec": 35, "heavy_load": false}`

3. **`GET /stream/{job_id}`** (Server-Sent Events `text/event-stream`)

   * While waiting in queue (every 3s heartbeat to prevent Cloudflare 100s Error 524 timeouts):
     `data: {"type": "queue", "position": 3, "eta_sec": 105, "heavy_load": true}`

   * While searching/browsing:
     `data: {"type": "status", "message": "Reading top web pages with Chromium..."}`

   * Once sources are gathered:
     `data: {"type": "sources", "sources": [{"index": 1, "title": "...", "url": "..."}]}`

   * Live token streaming:
     `data: {"type": "token", "content": "word "}`

   * Completion:
     `data: {"type": "done"}`

## Subagent Pair 1: Frontend Website & Playwright Visual QA (Minutes 5–50)

### Subagent 1A — UI & Website Engineer

Design and build the full multi-page static website for `github.io`, closely inspired by the clean, independent, no-bloat open-source aesthetic of **`https://ladybird.org/`** (bold crisp typography, high-contrast minimalist layout, generous whitespace, dark/OLED-friendly theme, zero marketing fluff, clean terminal blocks, and prominent product screenshots).

1. **`index.html` (Ladybird-Style Landing Page):**

   * **Sticky Navbar:** Project logo/name, links to `Chat`, `Architecture`, `Self-Host`, `Roadmap`, `FAQ`, and `GitHub`.

   * **Hero Section:** Bold headline (e.g., *"A truly independent, private AI"*), concise subtitle explaining uncensored 3B local inference + live human-like web browsing + zero database, two CTAs (`Launch Private Chat →` and `Self-Host in 1 Command`), followed by a **large, crisp browser-framed hero screenshot** of `chat.html` in action.

   * **"What Makes It Different" (3-Column Grid):**

     * *Independent & Unfiltered:* Open-weight 3B abliterated model, MIT codebase, zero corporate guardrails or telemetry.

     * *Human-Like Web Grounding:* Uses real headless Chromium + Trafilatura to read live JS pages and cite `[Source 1]` inline—drastically cutting 3B hallucinations.

     * *Zero-Database Privacy:* Chat history, endpoint URLs, and API secrets live exclusively in your browser's `localStorage`.

   * **Quick Start / Self-Host Section:** Clean Ladybird-style terminal snippet showing `git clone`, `./backend/install.sh`, and `./backend/start.sh`.

   * **Real-World Performance & Wait-Time Section:** Clean table showing realistic CPU timings on Altare (1 user: \~2–15s to first token / \~35–50s total; 10 users FIFO queue: \~5–8 mins with live countdown).

   * **Future Upgrade Roadmap Section:** Explicitly list scalable next steps when traffic grows (0-cost multi-node `config.json` load balancing, `ik_llama.cpp` CPU acceleration, GPU upgrade to 7B–14B models, and persistent Chromium on 8 GB+ RAM).

   * **FAQ Section:** Clear answers on privacy, `localStorage`, why 3B + browser beats raw 3B, MIT licensing vs upstream model weights, and 24/7 free access.

   * **Screenshot Showcase:** Embed real screenshots captured by Subagent 1B in every major section/page.

2. **`chat.html` (Private ChatGPT/Gemini-Style Interface):**

   * Pure OLED-black minimalist chat UI with Markdown rendering (`marked.js`) + syntax-highlighted code blocks + one-click Copy buttons.

   * **Live Queue & Heavy-Load Banner:** When `heavy_load: true` or `type === "queue"`, display a dynamic status pill above the input bar: *"Server under heavy load — you are #X in queue (\~Ys wait)"* that updates live every 3 seconds via SSE.

   * **Live Status & Source Chips:** Show live browsing status (*"Searching DuckDuckGo..."* → *"Reading pages with Chromium..."*) and render clickable `[1] Title` source chips above every AI reply.

   * **Live Word-by-Word Token Streaming:** Append tokens smoothly from `GET /stream/{job_id}`.

   * **Privacy-First Settings Modal:** Auto-loads default endpoint from `config.json` on first visit, but lets any user override with their own Cloudflare Tunnel URL, optional `API_SECRET`, or a BYO OpenAI-compatible endpoint—all saved only in `localStorage`.

   * **Controls:** Toggles for `Live Web Search`, `Full Chromium Page Read`, `New Chat`, and `Export/Clear Local History`.

3. **`architecture.html` (Technical Deep Dive & Altare Setup):**

   * Visual ASCII/SVG architecture diagram, 4 GB RAM budget table, anti-hallucination pipeline explanation, and embedded Playwright screenshots of the settings modal and queue UI.

### Subagent 1B — Playwright Visual Capture & E2E QA Engineer

Write and run `scripts/capture_screenshots.py` using **Playwright**:

1. Spin up a local HTTP server for the static site and a lightweight mock SSE server (so UI states can be captured deterministically even before `llama-server` is compiled).

2. Capture crisp, high-DPI PNG screenshots into `assets/screenshots/`:

   * `hero-chat-desktop.png` (1440×900 — `chat.html` showing a rich web-grounded answer with clickable `[Source 1]` chips and code blocks).

   * `queue-heavy-load.png` (1280×720 — `chat.html` displaying the live *"Server under heavy load — #3 in queue"* banner).

   * `settings-modal.png` (1280×720 — `chat.html` with the localStorage Server Settings modal open).

   * `mobile-chat.png` (390×844 — responsive mobile view of `chat.html`).

   * `landing-overview.png` (1440×900 — `index.html` verification).

3. Embed these screenshots cleanly into `index.html`, `architecture.html`, and `README.md` with proper `alt` tags, subtle borders, and responsive sizing.

4. Verify zero console errors, zero broken image links, and full mobile responsiveness.

## Subagent Pair 2: Altare 4 GB Backend, Streaming & Anti-Hallucination Engine (Minutes 5–50)

### Subagent 2A — LLM Server & Altare 24/7 Infrastructure Engineer

Optimize everything specifically for **Altare Free Server constraints (4 GB RAM hard cap, 1.25 vCPU Intel Xeon, 20 GB Disk, no GPU, Docker/Pterodactyl environment without `systemd`)**:

1. **`backend/install.sh`:**

   * Install build tools (`build-essential`, `cmake`, `git`, `wget`, `python3-venv`, `libcurl4-openssl-dev`).

   * Clone and compile `llama.cpp` with `-DGGML_NATIVE=ON` and **`-j 2`** (strictly cap parallel compiler jobs so building never triggers an OOM kill on 4 GB RAM).

   * Download `Qwen2.5-3B-Instruct-abliterated-Q4_K_M.gguf` (\~2.0 GB) into `models/model.gguf` (allow overriding via `MODEL_URL` env var).

   * Create Python venv, install `backend/requirements.txt`, install Playwright Chromium + OS deps.

   * Install `cloudflared` binary.

2. **`backend/start.sh` (24/7 Auto-Restart Watchdog — No `systemd`):**

   * Launch `llama-server` with strict 4 GB RAM optimization flags:

     ```
     ./llama.cpp/build/bin/llama-server \
       -m models/model.gguf \
       --host 127.0.0.1 --port 8080 \
       -t 2 -c 4096 --parallel 1 \
       --cache-type-k q8_0 --cache-type-v q8_0 -fa on \
       --no-mmap
     
     ```

   * Wrap `llama-server`, `uvicorn backend.server:app`, and `cloudflared` (`--protocol http2`) inside background `while true` watchdog loops so any crash or OOM auto-recovers within 3 seconds.

   * Support both **Named Cloudflare Tunnel** (via `CLOUDFLARED_TOKEN` env var for permanent 24/7 custom/free subdomain URLs) and **Quick Tunnel** fallback (`--url http://127.0.0.1:8000`).

3. **`config.json`:**

   * Create root `config.json` supporting a single URL or an array of backend endpoints for future multi-node load balancing.

### Subagent 2B — FastAPI Async Queue, SSE Streaming & Anti-Hallucination Engineer

Build `backend/server.py` to maximize **3B model accuracy** while surviving **10–100 concurrent users** without OOM crashes or Cloudflare timeouts:

1. **In-Memory Async FIFO Queue & SSE Streaming (Zero Database):**

   * Maintain an `asyncio.Queue` and in-memory `jobs` dict (<5 MB RAM for 100 queued prompts).

   * `POST /enqueue` validates optional `API_SECRET`, enforces **1 active job per `client_id`/IP hash** (returns HTTP `429` if they already have a pending job), enqueues the job, and returns `job_id`, `position`, and `estimated_wait_sec` in <50 ms.

   * Single background worker (`asyncio.create_task`) processes jobs strictly FIFO (`Semaphore(1)`) so `llama-server` and Playwright never collide on RAM.

   * `GET /stream/{job_id}` streams SSE heartbeats every 3 seconds while queued (keeping Cloudflare Tunnel alive indefinitely with zero Error 524 timeouts), then streams live status updates, source metadata, and real-time tokens from `llama-server` (`stream: true`).

   * Auto-delete completed/abandoned jobs from RAM immediately after streaming finishes or after a 5-minute TTL.

2. **5-Layer Anti-Hallucination & Human-Like Web Browsing Pipeline:**

   * **Step 1 — Query Rewriter:** For long prompts (>6 words), ask the 3B model (`temperature: 0.1, max_tokens: 24`) to distill the prompt into a clean 3–6 word search query.

   * **Step 2 — Live Search:** Query DuckDuckGo (`duckduckgo-search`) for top 3 results.

   * **Step 3 — Dynamic Load Shedding:** If `queue_size > 5`, automatically bypass heavy Chromium launches and use fast DuckDuckGo snippet grounding (`mode: "fast_search"`) so the queue drains 3× faster under load.

   * **Step 4 — Real Headless Chromium Reader (Playwright + Trafilatura):** When `deep_read=True` and `queue_size <= 5`, launch Playwright Chromium inside `browser_lock = asyncio.Semaphore(1)` with mandatory container flags (`--no-sandbox`, `--disable-dev-shm-usage`, `--disable-gpu`, `--disable-extensions`, `--renderer-process-limit=1`), realistic User-Agent, short scroll (`mouse.wheel`), extract pure article text via `trafilatura` (capped at \~2,400 chars per page, top 2 pages), and **close the browser immediately** in `finally:` so RAM returns to baseline.

   * **Step 5 — Strict Grounded Generation:** Trim conversation history to the last 4 turns to protect the 4,096-token context window. Inject cleaned `[Source 1]`, `[Source 2]` blocks with a strict system prompt: direct, unfiltered, zero lecturing, cite `[Source N]` inline, and explicitly state when retrieved sources lack the answer instead of inventing facts. Call `llama-server` with `temperature: 0.2`, `repeat_penalty: 1.12`, `stream: true`.

## Phase 3: Integration, Verification & Polish (Minutes 50–60)

Bring both subagent pairs back together and execute this final checklist:

1. Run `python3 -m py_compile backend/server.py` and verify `backend/install.sh` / `backend/start.sh` syntax with `bash -n`.

2. Run a mock-LLM integration test hitting `POST /enqueue` (simulating 10 concurrent users) + `GET /stream/{job_id}` to confirm FIFO ordering, live queue heartbeats, dynamic load shedding (`queue > 5`), and SSE token streaming.

3. Run `scripts/capture_screenshots.py` to generate final Playwright screenshots and verify all `<img>` tags in `index.html`, `architecture.html`, and `README.md` resolve cleanly.

4. Confirm `README.md` includes the exact Altare setup steps, screenshots, 1-user vs 10-user wait-time table, and future scaling roadmap.

5. Output a concise final summary listing all created files, test results, and exact commands to push to GitHub Pages and deploy on Altare.