# OpenLens

An independent AI workspace with live web research, steerable reads, and browser-local conversations. GitHub Pages serves the frontend, OpenLens Router runs the router and Fast CPU model, and a private Cloud GPU kernel can serve either Qwen4 35B or Qwen3 30B on two T4s (both verified sequentially on December 11, 2026; availability depends on Cloud GPU capacity). There is no server chat database or persistent cross-chat memory.

## GPU Lifecycle And Telemetry

The router persists six GPU phases in `data/gpu_state.json`: `SLEEPING`, `QUEUED_ON_KAGGLE`, `BOOTING`, `WARMING_UP`, `LIVE`, and `COOLDOWN`. Verified interaction on any page can wake one worker after six seconds; manually stopping it sets a durable hold. Start GPU or an explicit Cloud GPU model chat clears that hold. Selecting another GPU model never replaces a queued, booting, warming, or live worker. Every push first checks Cloud GPU status and refuses to duplicate a queued/running session; unknown status and batch-session limits pause retries. Cloud GPU is polled every 15 seconds during startup, queued sessions stay locked after 12 minutes with automatic retries paused, and three missed 30-second worker heartbeats trigger fallback.

Chat and Research emit live `metrics` frames every approximately 500 ms and a locked summary before `done`. Token counts use native timings or provider usage; omitted usage is explicitly marked estimated using UTF-8 streamed bytes divided by four, rounded up. Aggregate-only windows of 50 completions per model persist in `data/metrics_summary.json` and appear in `/api/live/stats`, presence snapshots, and `/live/`. No prompts, responses, identities, or cross-chat memory are stored in these files.

[Chat](https://gsor56.github.io/openlens/chat/) · [Live](https://gsor56.github.io/openlens/live/) · [Architecture](https://gsor56.github.io/openlens/architecture/) · [Status](https://gsor56.github.io/openlens/status/) · [Agent handoff](AGENTS.md)

[Deployment evidence and known gaps](docs/STATUS.md) distinguish mock test results from real hosted inference.

## Public Routes

| Route under `/openlens/` | Purpose |
| --- | --- |
| `/` | Home and workspace entry points |
| `/chat/` | Chat, searchable model selection, Research, and replayable What’s New carousel |
| `/live/` | Estimated active sessions, GPU state, and router connection |
| `/status/` | Current router health and recorded availability |
| `/architecture/` | Architecture Hub and index of all 25 guides |
| `/third-party-models/` | Hosted model usage, Auto routing, data sharing, and privacy |
| `/topics/<slug>/` | Technical guides listed in [the topic catalog](docs/TOPICS.json) |

Legacy chat, architecture, and topic bookmarks redirect to clean routes, preserving query strings and fragments. Edit the five source files in `docs/guides/` and regenerate with `python scripts/build_topics.py`. `python scripts/check_links.py` verifies routes, assets, and fragments under the Pages project prefix.

## How It Works

```mermaid
flowchart LR
  B[Browser and localStorage] --> P[GitHub Pages discovery]
  B --> T[Cloudflare HTTPS]
  T --> A[Altare FastAPI :8000 / one queue coordinator]
  A --> M[Bounded hosted inference slots]
  A --> R[Public search and HTTP page reads]
  A --> L[Fast CPU llama-server :8080]
  A -. authorized WebSocket .-> K[Kaggle: one selected Qwen on 2 T4s]
  D[Private Kaggle Dataset] --> K
```

- **Qwen4 35B (16K)** is the default preference; **Qwen3 30B (16K)** is independently selectable. Neither a Dataset nor a successful notebook preflight makes a model Live. One private worker loads one GGUF. A different selection never evicts it: the router reports the actual fallback, normally Fast CPU. The matching GPU takes over on subsequent turns only after authenticated inference succeeds.
- **Research** enables Search and Read pages together. The model chooses up to three actions and uses retrieved excerpts. Use Take over to pick a discovered source, add a short instruction, resume, or finish. Sources are inspectable; citation markers are not proof that every claim is accurate.
- **Streaming** sends task activity, actual model-provided thinking when available, and answer deltas over WebSocket, with SSE and JSON event-window fallbacks. Live Markdown, code copy, edit/resend, regenerate, Stop, and user-controlled scrolling work without changing model routing.
- **Presence** counts visible, interacted, non-WebDriver page sessions as an estimate, not unique people or authentication. It sends no chat text or account identifiers. Sessions and in-flight jobs expire from server RAM; chat history remains in the browser and can be cleared.

## Deploy on OpenLens Router and Cloud GPU

Install server dependencies only on the Linux host. The existing OpenLens Router target has 4,096 MB RAM, 125% CPU, 15,360 MB of disk, and no GPU. Do not download either GPU GGUF to OpenLens Router or the laptop; publish only source and public discovery in GitHub.

1. Start the CPU fallback on the Linux server with `bash backend/install.sh` then `bash backend/start.sh`. An already provisioned host can use `boot.sh` without recompiling. On the existing OpenLens Router Node template, use the Files API to upload the allowlisted runtime files, run read-back verification, and restart through the panel. GitHub push alone does not deploy OpenLens Router.
2. Both private production datasets are READY: Qwen3 is 18,556,686,304 bytes and Qwen4 is 33,102,024,960 bytes. **Do not republish them.** For a new deployment only, run `python kaggle_gpu/upload_model_dataset.py --owner OWNER --model qwen4-35b-a3b --publish` inside Cloud GPU with authorized read access to the weights. The helper checks size and SHA-256, stages in `/tmp/dataset_stage`, and creates a private dataset. Attach both inputs; the worker opens only the selected GGUF.
3. Prepare the private script kernel with both datasets, **GPU T4 ×2** and internet. Use `scripts/altare_ops.py --env PRIVATE_ENV provision-wake` to provision the Cloud GPU account credential on OpenLens Router only. A router wake stages a model-bound, single-use token in a private revision. The worker has 20 minutes to claim it and another 20 minutes after claim to register with its own in-memory inference key. OpenLens Router keeps only credential digests in `runtime/secrets/wake_tokens.sqlite3`. Keep that directory across restarts so a queued worker can still claim and a concurrent wake cannot take the slot. Only a manual run needs `GPU_SHARED_SECRET` in Cloud GPU Secrets.
4. Prefer a stable HTTPS hostname for OpenLens Router. With a Quick Tunnel, OpenLens Router discovers its current hostname from loopback metrics before each wake; the public site still needs a verified `config.json` update after a rotation. Confirm a real private Dataset mount, successful registration and a streamed answer on the exact GPU model before relying on automatic wake.

Cloud GPU stages the selected GGUF on local scratch when space allows, then runs a short local completion before registering. Qwen3 uses a 16K context and `q8_0` K/V caches. The Qwen4 Turing compatibility profile uses a 16K context, resident CPU per-layer embeddings, no speculative decoding, and `q8_0` K with `f16` V so Flash Attention can be disabled. Set `GPU_QWEN4_T4_COMPAT=0` in the worker environment to compare against the quantized V/Flash Attention profile. Read `docs/STATUS.md` for measured results rather than treating a ready `/health` as proof of GPU inference.

| OpenLens Router variable | Value or purpose |
| --- | --- |
| `CORS_ORIGINS` | Comma-separated trusted frontend origins without paths. Include `https://openlens.cv` if overriding the built-in list for production. |
| `ALTARE_PUBLIC_URL` | Stable HTTPS router origin, without a path |
| `KAGGLE_KERNEL_SLUG` | `OWNER/openlens-gpu` or the chosen private kernel slug |
| `DEFAULT_GPU_MODEL` | Default request preference: `qwen4-35b-a3b` unless set to `qwen3-30b-a3b`. |
| `GPU_MODEL_ID`, `KAGGLE_MODEL_DATASET` | Worker target and its private input slug. For the verified 30B input use `qwen3-30b-a3b` and `OWNER/qwen3-30b-a3b-gguf`. |
| `KAGGLE_QWEN3_DATASET`, `KAGGLE_QWEN4_DATASET` | Model-specific inputs attached to the same private worker; only the selected GGUF loads. |
| `KAGGLE_API_TOKEN` | Cloud GPU account API token authorized to push the private kernel; OpenLens Router environment or private runtime settings only |
| `GPU_SHARED_SECRET` | Optional pairing secret for manual worker registration (32–128 URL-safe characters, matching between OpenLens Router and Cloud GPU). Never required by an unattended worker. |
| `KAGGLE_AUTO_WAKE` | Default `1`; set `0` for manual-only wake while validating credentials/quota |
| `ENABLE_PYTHON_SANDBOX` | Default `0`; set `1` only to probe supported Linux isolation; failure leaves the tool unavailable |
| `CLOUDFLARE_TUNNEL_TOKEN` | Optional named-tunnel credential for stable discovery; not a GitHub Pages secret |
| `OPENLENS_API_SECRET` | Optional dedicated runtime secret for private job routes and manual GPU wake |

For a one-model-at-a-time rollout, write `1` to OpenLens Router's `runtime/secrets/gpu-wake-operator-only`. This pauses presence and browser-triggered wakes without a restart; authenticated operator wakes still work. Write `0` to resume normal operation after validation. A lost router connection doesn't release an active worker's reservation immediately: the authenticated worker can unregister after a router restart, or the reservation expires after the kernel run limit if it never checks out.
| `UPSTREAM_BASE_URL`, `UPSTREAM_API_KEY`, `UPSTREAM_MODEL` | Optional operator-managed inference for the default route when Cloud GPU is unavailable; Fast still selects local CPU |
| `NVIDIA_API_KEY` | Optional server-only NVIDIA Build trial key. On OpenLens Router, `scripts/altare_ops.py --env PRIVATE_ENV provision-nvidia` provisions only this key in the runtime secret file. Restart the router to load it. |
| `NVIDIA_REQUESTS_PER_MINUTE`, `NVIDIA_REQUESTS_PER_DAY` | Shared router limits on NVIDIA requests, defaults 40 per minute and 250 per rolling day. Research shares this budget; chat shows cancellable waits up to 65 seconds. |
| `HOSTED_CODE_TOKENS` | Output allowance for hosted coding, default 4096, range 4096–8192. Local CPU context is unchanged. Hosted Research synthesis has a separate 4096-token allowance. |

Never put credentials in a commit, `config.json`, or frontend assets. Keep Altare/GitHub administrative credentials in the private control workspace. See [infrastructure notes](backend/INFRASTRUCTURE.md) and [the backend contract](docs/BACKEND.md) for further configuration, timeouts, and failure handling.

The Third-party models group shows catalog availability. A 404 means unavailable, not necessarily deprecated. Opt-in **Auto** can use a ready compatible route when the selected one is busy and the router is under load. One coordinator keeps one Fast CPU slot and three hosted slots by default, with one active job per hosted model. Hosted routes receive the prompt and selected context; use Fast CPU with Auto off to keep text inference on the OpenLens server. See [usage and privacy](https://gsor56.github.io/openlens/third-party-models/).

The image path accepts a clear image request or `/image <description>`, but does not send it to a text model. Only routes with verified final image bytes are enabled. FLUX.2 Klein uses the maker’s public demo on Hugging Face Spaces. Only the image prompt is sent. Its separate allowance is one request per 30 seconds and 20 per rolling day. Set `ENABLE_MAKER_IMAGES=0` to disable it. FLUX 3 remains unavailable.

## Verify

Use an existing environment for development, or run dependency provisioning on CI/the Linux server. The program does not require installing anything on a client laptop. Static preview: `python -m http.server 8765 --bind 127.0.0.1`, then open `/chat/` or `/live/`. Live requests require the exact preview origin in CORS.

```sh
python -m py_compile backend/*.py backend/tools/*.py kaggle_gpu/*.py scripts/*.py
python -m unittest discover -s tests -v
python scripts/build_topics.py --check
python scripts/check_links.py
python scripts/check_interactions.py
python scripts/capture_screenshots.py
```

Tests and screenshots use deterministic fixtures unless explicitly marked live. Verify CPU with real OpenLens Router health and token events, and verify GPU separately through Cloud GPU device logs, register/unregister, and a streamed turn for each exact GPU model. GPU quotas, wake time, and availability depend on the hosting providers.

For an opt-in production check, `python scripts/check_live_hosted.py code --all` sends one real coding turn through the Pages model picker for each ready hosted chat, checks the actual route with Auto off, and parses (never runs) the emitted function. Use `research --all` for cited Architecture Hub answers or `threejs --model nvidia:moonshotai/kimi-k3.1-pro` for the original Kimi report. `--output report.json` saves timings and source URLs, not prompts, credentials or generated code. These checks consume quota; planner calls, transient retries and the one allowed answer continuation all share the same quota as ordinary chat.

## Privacy and Licensing

Prompts and recent context reach the selected backend or provider; retrieval can send search queries to third parties. The browser-local history is not encrypted by OpenLens. Visible thinking shows what the model emitted, not an independent audit of why its answer is correct. OpenLens is experimental. Its code is MIT licensed; model weights and hosting services retain their own terms. See the [privacy guide](https://gsor56.github.io/openlens/topics/privacy-and-storage/) and [model licenses](https://gsor56.github.io/openlens/topics/model-licenses/).
