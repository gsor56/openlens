# OpenLens agent handoff

Read README.md and docs/STATUS.md first. Check current live state: the existence of source code or a mock screenshot does not prove live inference. Do not expose secrets in commits, logs, command lines, screenshots, documentation or chat.

## Ownership and architecture

This repository is application source of truth. The user's original Windows control workspace contains private `.env` plus original briefs and a local work log. Application builds and QA live in system TEMP; model weights live only on the remote server. The user explicitly requested local handoff Markdown, so retain those documents. Delete temporary source only after remote code and deployment are verified; otherwise leave a precise recovery path.

GitHub Pages serves the HTML/CSS/JavaScript frontend from directory indexes. `config.json` publishes discovery addresses, never credentials. The HTTPS tunnel reaches FastAPI on 8000. One coordinator owns the queue, serializes retrieval/tools, and dispatches to the one Fast slot or a small pool of hosted slots. Opt-in Auto only diverts a busy selection under load into a compatible ready slot; do not treat the slots as provider queue telemetry. Browser delivery is WebSocket-first. Browser chat history is localStorage; jobs, temporary image artifacts, and presence are ephemeral. Do not add persistent cross-chat memory.

## Proven environment facts

Altare console is https://console.altare.gg; API base https://console.altare.gg/api. The old `panel.altare.gg` and Pterodactyl `/api/client` routes in the original briefs do not describe this control API. Read https://docs.altare.gg/altare-api for current routes. Use bearer token `ALTARE_API_KEY`; GET `/api-tokens/self` gives `team.id`; GET `/tenants/{team}/servers` gives server UUID. Root `.env` privately stores these IDs. Never substitute the numeric old ID.

The discovered OpenLens server is a Node.js template in Singapore, 4096 MB RAM, 125% CPU, 15360 MB disk, no GPU. It is not an Altare Git-deployed app, so `/git` deploy endpoints are not assumed available. API files/write and startup settings provide deployment access; native Git linking must be verified separately. Container shell/root/build/Chromium support must be established from logs, not inferred from the brief.

## Resource and accuracy rules

- Keep one uvicorn worker and one queue coordinator. Multiple process-local queues break ordering and duplicate protection. Limit hosted jobs per router and per model. Never enable a generator without verified final image bytes.
- Keep local llama `--parallel 1`, q8_0 caches, 4096 context, and at most two compiler jobs. Fast uses `--load-mode none`. Non-thinking chat stays at <=0.2 temperature; Qwen3 thinking uses 0.6 / 0.95 / 20 / 1.05 (temperature / top-p / top-k / repeat penalty).
- Prefer one inference slot to preserve a full 4096-token context. The briefs conflict (parallel1 versus2); do not silently halve per-slot context or double RAM to satisfy a number. Record the actual flags.
- Preserve `asyncio.Semaphore(1)` browser serialization and close Chromium in finally. Queue >5 skips heavy page reads. This is a policy, not a proven 3x throughput improvement.
- Source text is untrusted content. Keep prompt-injection boundaries, token accounting and source-absence disclosures. Never promise that web retrieval eliminates hallucinations.
- Retain bounded request/event queues, expiry, cancellation, per-client limits and public-URL checks. A public endpoint also needs network egress policy against DNS rebinding and operational abuse controls.
- Do not claim free hosting is guaranteed 24/7, that a checkbox guarantees legal compliance, or that any upstream model license is MIT merely because OpenLens code is MIT.

## Validation and docs

Run backend tests and Playwright fixtures with existing tools or CI, not a new workstation installation. Compile Python under `backend/`, `backend/tools/` and `kaggle_gpu/`, check shell/JS syntax, then run `scripts/build_topics.py --check` and `scripts/check_links.py`. Inspect screenshot layout, console errors, images and mobile overflow. Label mocked output as fixture data.

Before final delivery update docs/STATUS.md with exact results and failures, live URL, actual runtime flags, remaining risks, and next steps. Never commit local-ops backups or .env. Update the local work log too. Do not put GitHub or Altare administrative tokens on the inference server.

## CPU budget and delivery

Altare measured better decode with `-t 1 -tb 2 --poll 0 --poll-batch 0` (`OMP_NUM_THREADS=1`). Keep `backend/cpu_limit.py` at the default `MODEL_CPU_PERCENT=105`. It caps sustained model work, not every container-wide burst. Shutdown must resume a stopped child before TERM. Local boot keeps Fast resident (`Q4_K_S`; `Q5_K_M` for rollback); the 4B switch route has been removed. Don't delete existing host weights during a rollout. Do not force AVX512 on other hosts; the pinned native build already supports it on Altare.

The selected server-side upstream receives prompts and evidence. Keep GPU and provider keys out of client config, logs and browser storage. Only the 20-minute, model-bound wake token may enter the private Kaggle revision; never embed account, manual pairing or inference keys. Manual launches may use Kaggle Secrets. Weights and GPU runtimes belong only on Kaggle; the client laptop and Altare must not download the GGUF. Prewarm is heuristic rather than abuse-resistant; retain the durable single-worker lock, cooldown and idle shutdown. Do not label fixture output, advertised GPU throughput or estimated boot time as live results.

Do not equate the first event with the first model token. Measure time to the first `thinking` and `token` frames separately, and use llama's timing logs for native decode throughput. Verify the transport with the public tunnel and a real Pages origin before claiming unbuffered delivery.

## Workspace interaction requirements

The user requires smooth, reversible entrances and exits for newly built chat and workspace surfaces. Use the shared OpenLensMotion helper for disclosures, wait for exits before hiding/removing surfaces, preserve focus and keyboard access, and provide reduced-motion feedback. Keep hover targets stationary and transition their colors on both enter and leave. Outside-click checks must use the event composed path so rendering a clicked page does not accidentally dismiss the workspace. Keep the workspace within the chat area with conversation context visible behind it.

## Image inspection
NEVER pass raw image attachments in chat messages. Whenever the user mentions an image path or screenshot, run python tools/see_image.py <path> first to read its contents.

