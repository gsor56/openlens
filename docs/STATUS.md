# OpenLens build status

## Durable Kaggle boot claims · 2026-12-11 UTC

- The Qwen3 v12 console confirmed two T4s at 1.2 s and `Boot claim HTTP 403` at 12.4 s, both measured from process startup, not from token issuance. The old worker recorded neither the response body nor its headers; the historical 403 cannot yet be attributed to expiration, lost router state, or the edge. No CUDA warm-up or verified registration followed in v12.
- The router now stores digests, model binding, expiry, and single-use state in private SQLite. The claim window is 1,200 s from issuance and a successful claim gives the worker a separate 1,200 s to finish startup. Wake admission, live reservation, and cooldown share a transactional slot; an unconfirmed CLI push does not revoke a token that Kaggle may already have received. Only router-owned worker calls use these credentials; browser CORS restrictions are unchanged.
- Claim and register responses carry an OpenLens marker and correlation ID. The worker records a bounded, credential-redacted response body and diagnostic headers for failures, and the router logs the exact internal rejection reason. An originless server-to-server claim needs no CORS preflight. Use a stable HTTPS router origin for future restarts: ledger persistence cannot make a rotated Quick Tunnel hostname reachable.
- Altare accepted the restart at 18:15:50 UTC. The replacement tunnel passed Fast health and exact `https://openlens.cv` CORS at 18:16:07 UTC. The synthetic originless invalid-token probe received router-marked HTTP 403 with body `{"detail":"Invalid or expired wake credential."}`. Altare admitted exactly one authenticated, unattended Qwen3 wake at 18:16:10 UTC with public GPU wake paused. Qwen4 was not submitted. Verification requires native warm-up, authenticated router inference, and a non-fallback public turn.
- All 131 Python tests ran, one skipped; 30 Playwright fixture checks passed. Python compilation, Bash and JavaScript syntax, 25 generated guides, and 954 link/asset/fragment checks passed. No dependencies or model weights were installed on the laptop.

## Dual T4 cold-start diagnosis · 2026-12-11 UTC

- On `b13171`, Qwen4 v8 timed out after 210 s on its first local completion from the mounted Dataset. With local scratch and lazy reads disabled, v9 copied 33,102,024,960 bytes in 294.4 s, then became CUDA-ready after another 221.8 s of model loading. The two cards used 10,159/15,360 MiB and 10,353/15,360 MiB at readiness. The 8-token no-thinking local completion still timed out at 90 s. On v11 a faster 164.8 s scratch copy also ended in the same 90 s local timeout. None registered with Altare; the logs do not establish an OOM or an MTP error.
- The deployed follow-up `e47f038` uses resident, non-mapped CPU embeddings and tests Qwen4 with Flash Attention off, `q8_0` K / `f16` V, and `--spec-type none`. `b13171` requires Flash Attention for a quantized V cache; leaving it on `auto` with `q8_0` V is not the off test. A one-token raw decode separates the CUDA path from chat templating before the 8-token local warm-up. The router then requires its own completed, 16-token no-thinking probe with a 60 s deadline.
- A worker must claim the model-bound wake token within 600 s. The token is consumed on claim; only the worker's independently generated key can register that model by the existing 1,200 s boot deadline. This prevents the token from expiring during an already authenticated cold load without marking an unwarmed model Live.
- Altare passed Fast health and exact `https://openlens.cv` CORS after the 17:19:56 UTC restart; discovery commit `7798ad4` updated both fields. A public Fast WebSocket turn replied `PONG` in 4.842 s to first text and 5.067 s to completion. The 17:20 UTC unattended wake staged Qwen3 as private v12 with both Dataset mounts and no UI secret. GPU results require the matching route and visible text, not the launch receipt.
- Ran 126 Python tests (one skip), Python compilation, 30 browser checks, and the 31-route / 25-guide / 954-link check without installing anything on the laptop. The browser fixture now expects 16K on the Qwen4 badge.
- **Historical startup failures.** Altare submitted Qwen3 v12 at 17:20:08 UTC and Qwen4 compatibility v13 at 17:40:35 UTC after the cooldown. Neither had an accepted boot claim or registration; the Qwen3 403 was later recovered from its console. The tokens had expired when checked at 17:30:22 and 17:50:39 UTC. At 17:52 UTC Kaggle reported 0 s reserved out of a 108,000 s allowance, with 3,272.290 s used account-wide. Neither model was Live in those runs and native decode speed was unmeasured.

## Custom domain recovery and unattended Kaggle wake · 2026-12-11 UTC

- GitHub Pages moved to `https://openlens.cv`. The browser originally received no matching CORS header, even though Fast was healthy. The subsequent Altare restart invalidated the old Quick Tunnel (`530`). Runtime `d703644` allows the exact new origin; discovery commit `51702a9` points both entries to `https://speaker-slots-emily-charitable.trycloudflare.com`. At 12:45 UTC the site fetched `/health` with HTTP 200 and `status: ok`. `/enqueue` preflight also returned HTTP 200 with the exact origin and a one-day cache. Playwright rendered the healthy status card and a real Fast chat: 1.231 s to first text, 1.470 s to WebSocket `done`, no page errors.
- The reported Research run showed an unusable planner action followed by generic success. Hosted coding now keeps its deliverable when retrieval comes up empty; the activity panel distinguishes a planner limitation or excerpt fallback from a cited answer. A dropped hosted stream with partial text can continue once on the same model. Retries and continuations still use the shared 40-RPM admission queue. MiniMax Research returned a complete 90-line Three.js page with two citations over the Altare WebSocket (94.344 / 100.078 s first text / done). Current-domain Fast Research read the Hub plus two links and cited the Hub and Resource Budgets in 16.851 / 44.517 s. Kimi returned a complete 73-line Three.js page in live Playwright (9.493 / 22.796 s, normal stop); interrupted-stream recovery was exercised by fixtures, not induced in that live run.
- Both private datasets are READY. Unattended launch uses a 600-second one-time registration token; only a manual run needs a Kaggle UI secret. The initial Altare push failed before any new revision: Kaggle CLI 2.2.5 imported undeclared `six`. Installed pinned `six==1.17.0` on Altare without restarting chat, restored the normal CLI, and updated the bootstrap to repair existing installations. Altare's next automatic push created private `openlens-gpu` v7 with both mounts and **Qwen4 selected**; the concurrent explicit Qwen3 request was not accepted, so it did not launch another worker.
- v7 confirmed two physical T4s, the private GGUF mount, and one-time wake authentication with no UI secret. CUDA `b13171` returned ready after a 262.1 s cold load. The first local completion then hit its 210 s read timeout before the tunnel and registration stages. At 13:13 UTC the wake grant expired and the router returned to Sleeping; no authenticated router inference or public GPU turn occurred. Qwen3 remains unverified. Do not resubmit while a run or cooldown is active; test Qwen3 explicitly next and profile Qwen4's first decode separately.
- GitHub Python, generated-guide, link, shell and JavaScript checks passed for the backend and discovery commits. No dependencies or GGUF files were installed on the laptop. Keep a stable router hostname for future releases to eliminate the discovery gap after restarts.

## Hosted completion rollout · 2026-12-11 UTC

Runtime release `ff6b3db`. Altare accepted that restart at 10:52:46 UTC. At 10:54:00 UTC its Quick Tunnel passed `/health` and Pages-origin CORS; Pages discovery subsequently matched. Neither Kaggle preference was a verified live GPU at this checkpoint.

**Live matrix.** All 13 selectable hosted **chat** models (including intermittent entries) returned a parseable multiline `square_sum` implementation on their requested route with Auto disabled. Generated code was inspected, not executed. Research ran through the real Pages picker and job WebSocket, not mocks: 13/13 finished with citations mapped to a source chip for the Architecture Hub; 12/13 were model-cited answers without an appended excerpt fallback. Times are seconds from submission to first visible answer text / `done`, not time to a status or reasoning frame.

| Selected hosted model | Python code: first / done | Research: first / done | Research result |
| --- | ---: | ---: | --- |
| MiniMax M3.1 Flash | 4.078 / 4.953 | 45.032 / 46.438 | cited answer |
| Mistral Large 4 | 8.093 / 18.109 | 115.641 / 123.344 | cited answer |
| Kimi K3.1 Pro | 30.890 / 31.562 | 24.891 / 28.125 | cited answer |
| Nemotron 3 Nano Omni | 3.140 / 3.750 | 12.266 / 13.688 | cited answer |
| Nemotron 3 Ultra | 1.422 / 3.109 | 17.438 / 21.406 | cited answer |
| Nemotron 3.5 Bolt | 1.391 / 1.500 | 2.609 / 3.562 | cited answer |
| Nemotron 3.5 Lightning | 5.906 / 6.297 | 22.937 / 24.031 | cited answer |
| Nemotron 3.5 Super VL | 1.500 / 1.984 | 6.047 / 7.156 | cited answer |
| Laguna XS 2.1 | 1.140 / 2.203 | 75.906 / 78.156 | cited answer |
| Step 5 Preview | 7.797 / 9.328 | 14.906 / 18.687 | cited answer |
| Inkling 2 Mini | 1.578 / 1.781 | 7.187 / 7.828 | cited answer |
| Inkling 2 Small | 4.234 / 5.844 | 47.454 / 52.516 | cited answer |
| GLM 5.3 Flash | 147.485 / 148.141 | 181.437 / 181.469 | excerpts only |

The coding matrix used the public API and WebSocket. Laguna's first response finished but did not pass the probe's fenced-Python AST check; GLM's first final-release probe failed to connect before enqueue. The table uses their successful Pages rechecks rather than silently counting those failed attempts. Before fixing the transport timeout, GLM returned zero characters in 56.047 s. It remains a slow/intermittent selection. A source match is not proof that every requested fact was included. The literal GitHub Pages/Altare/Kaggle coverage check missed at least one name on: Nemotron 3.5 Bolt. Failed Research checks: none.

GLM's isolated Pages recheck returned its own cited summary: 164.094 s to first text, 166.813 s to completion, `finish_reason=stop`, no excerpt fallback. Across the matrix and this explicit recheck, all 13 hosted chats demonstrated model-written cited Research, but GLM did **not** do so on its first final-release attempt.

**Reported failures and fixes.**

- The shared hosted handler previously used a 512-token ordinary answer budget, accepted any non-null finish reason and discarded tool-call deltas. The old one-sentence Kimi incident was not captured; the original baseline returned 2,073 characters in 32.375 s, so its exact finish reason is unknown. Coding now gets 4,096 output tokens by default (up to 8,192), no tool schemas on plain coding, one bounded same-model continuation for an unfinished artifact, and a clear terminal error when it cannot complete. A split identifier no longer gains an invented newline. New short demos request compact, complete artifacts. The original `generate a page using 3JS` prompt produced a closed HTML document containing Three.js renderer/scene code on Kimi, 2,140 characters; 8.891 s first text / 24.547 s done, without a continuation.
- A hidden 55 s HTTP read timeout overrode the longer application deadline. The transport now uses the phase deadline. All planner, synthesis, continuation and transient retry requests use the same per-router 40 RPM / default 250 per rolling day limiter, including 429 retries. `Retry-After` is honored; waits are bounded/cancellable. Unit tests exercise 429 and retries without deliberately exhausting live quota. No account rotation or limit bypass.
- Kimi Research previously read two pages but returned zero answer characters in 37.672 s. A planner-only empty result could disable its own synthesis route. Planner failures are now isolated, supplied URLs open without a wasted hosted call, and synthesis has a separate 4,096-token budget rather than consuming its answer allowance on a second planning pass. Research can return explicitly labeled excerpts if synthesis really fails. A separate Python-tool bug called its activity helper before definition. The old presence socket traceback is not evidence the Research job socket failed. Live Fast CPU Research: 59.812 s / 78.500 s with the Architecture Hub source.
- Separate image smoke check: hosted Bolt answered PONG in 1.350 s, but the Pages image turn displayed no image within 85 s. A distinct FLUX.2-only API turn reached the maker endpoint, which returned an error event and no image (1.641 s). The provider did not distinguish a declined request from unavailable GPU capacity. No placeholder, fallback text model or successful image claim.

**Kaggle handoff.** `openlens-gpu` v3 ended at 211.44 s, consistent with the old 180 s cold-load timeout after setup; that old log did not identify the stage. The revised worker allows 600 s and records safe stage timings. The actual v4 run failed earlier: Kaggle's secret service returned HTTP 400 at `UserSecretsClient.get_secret("GPU_SHARED_SECRET")` (~1.12 s), before CUDA startup, a tunnel or router verification. This was not an observed Altare secret mismatch. The retained router log had zero registration/probe records at readback. The private **v6 quick-save** has the current router, Internet, T4 ×2, both exact READY private inputs, and Qwen3 selected; it did **not** start another run. From the private worker editor, attach the existing `GPU_SHARED_SECRET` to this notebook under **Add-ons → Secrets**, then **Save & Run All** from that editor. Do not put the value in code, chat, metadata or a Dataset. Verify `active_model_id=qwen3-30b-a3b` and a real non-fallback chat turn before announcing Live.

Qwen4's private Dataset is READY: `Qwen4-35B-A3B-abliterated-Mix-33G.gguf`, 33,102,024,960 bytes. Qwen3's private input is 18,556,686,304 bytes. Both were verified via authenticated Dataset listings and kernel metadata; only one model loads. The staged Qwen4 arguments include `-c 32768 --load-mode mmap --lazy-mode on -ot per_layer_token_embd=CPU --presence-penalty 1.0`. The release selector returned `b13171` with both hash-pinned CUDA assets; the option names also exist in that tag's upstream CLI source. This is **not** proof of a Qwen4 allocation, memory fit or inference. Do not republish either Dataset.

**Regression checks:** 111 Python tests ran, 110 passed and one Linux-specific test skipped. Playwright fixtures: 30 interaction checks and 9 capture checks passed. Python, shell and JavaScript syntax checks passed; verified 25 guides, 31 clean routes and 954 relative links/assets/fragments. Reproduce production checks using `scripts/check_live_hosted.py`; reports are opt-in because they use real quota.

## Two selectable Kaggle models · 2026-12-11 UTC

- Live GitHub Pages check of release `0524374`: selecting Qwen4 yielded `model_id=fast, fallback=true` (5.216 s first text, 6.519 s done); selecting Qwen3 yielded the same actual CPU route (1.498 s first text, 1.630 s done). Both the picker and the Live dashboard showed Pending. The four maker logos matched their slides and the settings close icon was visible in dark mode. Hosted Bolt separately returned PONG in 1.368 s (1.351 s first text). A downloaded FLUX.2 WebP decoded to 512×512, 4,092 bytes; its image frame arrived in 3.365 s.
- Private Kaggle read-back: `openlens-gpu` v2 is quick-saved **without running**, configured for Qwen3, the verified private Dataset, T4 ×2, Internet, and the post-restart router address. `openlens-qwen4-dataset-publisher` v1 is a separate private **CPU-only** quick-save. Once access to the gated repo is granted, enable `HF_TOKEN` on that publisher and run it there. It verifies the source and file hash and submits a private Dataset create. Do not switch the production worker until that Dataset is READY and the Qwen4 GPU run can be independently checked.

- **Qwen3 30B is not working in public chat yet.** Its private Dataset is READY and the separate two-T4 Kaggle preflight generated text; neither is a registered production worker. The private `openlens-gpu` quick-save attaches that Dataset without starting a session. The owner must enable its existing `GPU_SHARED_SECRET` under Kaggle **Add-ons → Secrets** and Save & Run with GPU T4 ×2. Do not send that secret in chat. Automatic wake remains off on the rotating tunnel.
- Qwen4 35B is the default **preference**, not a claim of GPU availability. Verified the 33,102,024,960-byte Mix-33G file's revision and SHA-256 from repository metadata. An authenticated weights HEAD returned HTTP 403 GatedRepo. No weights were downloaded or uploaded; no Qwen4 inference or 32K memory fit is claimed. Request access to the exact repo, authorize a read-only HF token in the private Kaggle publisher, then stage a private Dataset using the README instructions.
- One private worker loads one preset. The router requires the claimed model in the worker inventory and a completed, nonempty authenticated WebSocket inference check before registration. A different or missing preset uses the disclosed fallback. Only the matching model gets a Live badge. CUDA release selection requires both official CUDA 12.8 archives and SHA-256 digests; the verified minimum/fallback is b13171.
- Altare accepted the dual-model restart at 09:00:13 UTC. Six runtime files passed read-back. At 09:01:45 UTC the Pages-origin health check passed on `https://lakes-occupational-beverage-potatoes.trycloudflare.com` with Fast available and **both GPU presets pending**. Python: 102 passed, one Linux-only skip. Playwright: 30 interaction and nine capture checks passed; all 31 routes and 954 relative links/assets/fragments verified.
- On the preceding live Pages release, hosted Bolt returned PONG: 2.207 s to first text, 2.233 s to done. A real FLUX.2 image frame arrived at 3.568 s and downloaded as a decoded 512×512 WebP (5,636 bytes). These were hosted text and image routes, **not Kaggle**.

## Image generation, hosted quota and Kaggle pairing · 2026-12-11 UTC

- Nine targeted hosted probes still returned 404. That does not establish deprecation. The new limit is 40 requests per rolling minute, 250 per rolling day, with visible cancellable waits and no replay after partial output. FLUX 3 remains disabled. A second public endpoint from the FLUX.2 maker returned a decoded 512×512 WebP through the adapter in 8.125 s before deployment.
- Kaggle returned READY and private for the 18,556,686,304-byte 30B Dataset. A separate private preflight returned PONG on two 15,360 MiB Tesla T4s using the verified import output: 74.467 s to first text cold, 74.513 s total. This was not a public router turn. The router pairing key passed read-back; the production notebook still needs permission to read the corresponding Kaggle Secret.
- Altare accepted the restart at 08:19:05 UTC. Six runtime files matched by read-back; Fast and Pages CORS passed at 08:19:18 UTC. The 100-test Python run passed with one skip; 30 browser interaction and nine capture checks passed (fixtures). No packages or weights were installed on the operator’s machine.

## Hosted routing, model showcase and privacy · 2026-12-11 UTC

- The composer now says **Third-party models** and links to `/third-party-models/` for usage, data-sharing, retention, quotas and licensing. What’s New uses captured maker marks, auto-rotation, desktop drag, touch swipe, keyboard navigation, and one-time logo effects. Qwen3 30B remains pending; no Kaggle setup or weights were changed.
- The catalog contains 35 hosted entries: 11 Working chat, two Intermittent chat, three verified API-only, four Specialized, two Unverified, and 13 Unavailable. Kimi K3.1 Pro streamed an exact test reply through Altare with the new non-thinking request format: **4.812 s** to first text, **5.015 s** to completion. Its earlier failures still warrant the Intermittent badge. The corrected GLiNER2 request returned a labelled synthetic entity and offsets; it is API-only, not a chat option. Gemma and the other inaccessible endpoints were not relabelled as deprecated.
- Opt-in Auto defaults to a threshold of three active-plus-queued jobs. One Fast slot and three hosted slots are available, at most one job per hosted model, with retrieval and tools serialized. These are router slots, not external queue telemetry. Under light load Fast stayed selected (4.500 s to first text). In a live ten-client burst, peak active jobs were four; eight opted-in turns rerouted to Nemotron Bolt, Laguna or MiniMax and finished in **1.781–2.546 s**. The pinned Fast turn remained on Fast and finished in **3.984 s**; cancellation of the held Fast job returned HTTP 200 in **0.203 s**.
- Image intents, verified-model selection, and expiring downloads work in fixtures. Neither FLUX endpoint produced a successful image: both returned a `CONTENT_FILTERED` placeholder on benign probes, including the documented request settings. Cosmos3’s dedicated hosted endpoint returned 404. No usable free image route was verified, so production correctly returns 503 for image requests rather than sending them to a text model.
- Altare verified all five runtime files by read-back and accepted restart at 06:21:53 UTC. Fast readiness and Pages CORS passed at 06:23:07 UTC on `https://bruce-notes-establishment-advertisement.trycloudflare.com`; `43270fb` refreshes Pages discovery. Fast runtime flags and CPU/RAM configuration are unchanged. This is still a Quick Tunnel; future restarts may rotate it.
- Live GitHub Pages smoke test at 06:49:43 UTC: Nemotron 3.5 Bolt returned the expected reply over WebSocket. First text and `done` were both recorded at **1.313 s** from Send, rounded to milliseconds. Chat fetched discovery once; the picker showed 35 hosted entries plus Fast CPU and pending Qwen3 30B. The privacy guide opened, `/status/` showed **Server is up**, and no JavaScript page errors occurred.
- The static-only showcase update refreshes seven captured maker marks and keeps the Black Forest Labs mark readable on dark backgrounds. Playwright decoded all 14 hosted maker marks at 1,440 px in light mode and 390 px in dark mode. No composer layout change or Altare restart is needed.
- Local verification: 93 Python tests passed and one Linux-only check was skipped on Windows. All 30 Playwright interaction checks and nine capture checks passed, with no page errors. Python, shell and JavaScript syntax passed; all 25 generated guides, 31 clean routes, and 954 relative links/assets/fragments validated. Tests used existing tools, with no workstation installation.

## NVIDIA Build catalog, 2026-12-10 UTC

- The NVIDIA Build key’s model endpoint listed 33 entries. All 33 received a hosted text-stream probe; eight relevant entries also received a text-embedding probe. The final catalog contains **11 Working** chat routes, **one Intermittent** chat route, two verified embedding-only routes, four specialized models whose text endpoints responded but whose task accuracy was not tested, three unverified specialized endpoints, and 12 unavailable entries. No provider response established deprecation. A 404 is **Unavailable**, not **Deprecated**.
- Nemotron 3.5 Lightning needed a 256-token test budget to produce final text. GLM 5.3 Flash produced final text on retry, after 54.39 s in the direct provider test. Nemotron 3.5 Embed 1B and 8B returned 2,048- and 4,096-dimensional vectors respectively. These are endpoint checks, not model quality or uptime guarantees.
- The composer searches the full catalog and displays eligibility from the connected router’s health response. What’s New gives each NVIDIA model its own palette, emblem and description. It rotates on its own, can be paused, swiped or opened at a chosen model, and respects reduced motion. Viewing it does not change the selected model or consume inference quota. The Qwen3 30B slide retains the official mark and stays **Pending** until Kaggle inference is live; Fast CPU remains the fallback.
- Local QA: 89 Python tests passed and the Linux-only isolation check was skipped on Windows. All 29 Playwright fixture interactions and nine capture checks passed. Syntax checks and all 30 routes and 931 links/assets/fragments passed. No new workstation dependencies were installed.
- Altare staged four runtime files and verified the key by read-back without logging it. Restart was accepted at 19:20:41 UTC. At 19:21:03 UTC the replacement Quick Tunnel, `https://trackback-buses-stripes-equivalent.trycloudflare.com`, returned healthy Fast CPU and advertised the 33 NVIDIA entries with Pages CORS and WebSocket enabled. The Kaggle GPU was sleeping with wake unconfigured.
- The `52ee285` Checks and Pages deployment succeeded. Live Playwright found all 35 menu entries (NVIDIA plus two Qwen options), verified the responsive picker and launch preview, and streamed Nemotron Bolt over the published WebSocket with zero page errors: 1.000 s to first text and 1.031 s to completion. Both Fast CPU and the default Qwen 30B preference returned a real Fast CPU reply. API-only Embed returned HTTP 503 on `/enqueue` and an unknown NVIDIA ID returned HTTP 422.

| NVIDIA model (Altare WebSocket) | First text | End | Result |
| --- | ---: | ---: | --- |
| MiniMax M3.1 Flash | 1.422 s | 1.500 s | Exact test reply |
| Mistral Large 4 | 17.156 s | 17.281 s | Exact; reasoning at 5.610 s |
| Kimi K3.1 Pro | — | 15.687 s / 15.765 s | Two provider errors; disabled |
| Nemotron 3 Nano Omni | 1.766 s | 1.891 s | Exact |
| Nemotron 3 Ultra | 1.859 s | 1.984 s | Exact |
| Nemotron 3.5 Bolt | 1.407 s | 1.532 s | Exact |
| Nemotron 3.5 Lightning | 3.109 s | 3.203 s | Exact; real reasoning frames |
| Nemotron 3.5 Super VL | 1.453 s | 1.593 s | Exact |
| Laguna XS 2.1 | 1.188 s | 1.266 s | Exact |
| Step 5 Preview | 3.359 s | 3.437 s | Exact |
| Inkling 2 Mini | 1.250 s | 1.344 s | Exact |
| Inkling 2 Small | 13.266 s | 13.469 s | Exact |
| GLM 5.3 Flash | 49.437 s | 49.531 s | Exact on retry; first attempt timed out at 55.438 s |

Times are measured from submission with a short, fixed test prompt; they do not establish sustained throughput. Rate and availability badges can change in response to the provider. NVIDIA’s hosted trial is not the private dual-T4 Kaggle engine.

- The final badge rollout uploaded and read back only the NVIDIA catalog and its router module. Restart was accepted at 19:34:11 UTC. At 19:35:28 UTC the replacement tunnel `https://mostly-produce-containers-initiative.trycloudflare.com` returned HTTP 200 and Pages CORS: Fast ready, 33 NVIDIA entries with 12 selectable, and Kaggle sleeping with no wake configuration. The static discovery update publishes only the verified origin, not credentials.

## 30B routing, live presence and clean routes, 2026-12-10

- The static frontend now has directory-based Chat, Live, Status and Architecture routes, 25 technical guides, and a replayable reduced-motion-aware launch intro. The router keeps one inference queue and resident Fast CPU; its 30B route is conditional on a registered private Kaggle worker. No persistent cross-chat memory was added, and nothing was installed on the workstation for this release.
- Local verification: 84 Python tests discovered, 83 passed and one real Linux sandbox test skipped (Windows fixture host). All 24 Playwright interaction checks and nine capture checks passed with no page/console or request errors in the capture suite. Python compiled 20 backend, Kaggle and QA scripts, runtime imports worked, six JavaScript files and three shell scripts passed syntax, and the link checker verified 30 clean routes and 930 relative links/assets/fragments.
- The Kaggle CLI pin supports the staged machine-shape metadata, and the pinned CUDA release assets and flags were checked against their upstream release. Fixtures cover register/unregister, prewarm limits, presence, authenticated relay, model routing, and fallback. They do not establish two-T4 allocation, mounted Dataset availability, native GPU throughput, Kaggle quota, real idle shutdown, or Linux sandbox isolation on Altare. Keep automatic wake off when validating the first private kernel. See the deployment checklist in [README](../README.md#deploy-on-altare-and-kaggle).
- Altare read-back matched all 17 uploaded runtime files. Restart was accepted at 17:00:05 UTC; the replacement Quick Tunnel returned Fast ready at 17:01:36 UTC with WebSocket enabled. The GPU preference defaults to 30B, while this deployment has no configured wake and routes to Fast CPU. The hosted Python tool reports unavailable. The Quick Tunnel can rotate again; use a stable named tunnel before provisioning Kaggle.
- Release `873ebe8` passed GitHub Checks and Pages deployment; all 30 public routes returned HTTP 200. A direct Altare WebSocket greeting took 1.198 s to its first token and 1.942 s to finish, with Search skipped. The one-shot Python release lookup completed in 1.356 s and cited the official release page. Pages streamed a fallback greeting at 1.239 s to first token and 2.101 s to completion. The observed presence WebSocket round trip was 131 ms. These are individual live samples, not throughput promises.
- The first live mobile Research run exposed a pointer obstruction: the Activity pane covered the composer Stop button. The UI follow-up adds Stop to the pane itself, blends the launch into the chat background, centers the dismiss icon, removes repeated notices, and makes the desktop sidebar collapsible, with a dismissible mobile drawer. The Playwright suite has 27 checks covering those interactions, including icon actions below the user bubble and cancelling with the pane open.
- The UI follow-up (`baf0ea9`) passed GitHub Checks and Pages deployment without an Altare restart. Live Playwright verified the centered dismiss glyph (0 CSS px offset), the sidebar, and the actual Fast fallback label with no repeated badge. The real greeting streamed in 1.699 s to first text and 2.187 s to completion.
- Live at 390 px, Take over paused in 1.684 s. The user-selected Architecture Hub preview contained the published disk budget by 2.875 s. Steering and Resume were accepted; Stop returned HTTP 200 in 0.257 s, and the router was observed idle 0.678 s from clicking it. This did not measure native slot-release time or Research synthesis accuracy. The two chat turns fetched discovery once and had no page errors. The Live dashboard connected in the browser without the redundant connection label and showed a 122 ms WebSocket round trip.
- The What's New emblem uses a transparent Playwright capture of the mark from the [official Qwen3 artwork](https://github.com/QwenLM/Qwen3), served from `assets/qwen3-mark.png` without a third-party request. Playwright confirmed replay, floating motion, reduced motion, dismissal, and an unobstructed composer at 1366 and 390 px. Jump to bottom now uses theme colors: measured label contrast is 14.30:1 in dark mode and 17.93:1 in light mode. All 27 interaction checks and nine screenshot-fixture checks passed, 83 Python tests passed with one Linux sandbox test skipped on Windows, and the link checker verified all 30 routes and 931 relative links/assets/fragments. No Altare restart is needed for this frontend-only change.

## Public tunnel recovery, 2026-12-09

Altare's loopback API and Fast model were healthy. The previously published Quick Tunnel returned HTTP 530 after cloudflared registered a replacement at 16:47:04 UTC. The new endpoint, `https://roads-energy-agent-sparc.trycloudflare.com`, returned HTTP 200 with `model_ready: true` and allowed the Pages origin. `7f15271` published it without another server restart or runtime changes.

Live Playwright confirmed the published chat reached `/health`, streamed a real `hi` reply over WebSocket, and completed in 11.609 s from Send. The public status page read **Server is up**. A Quick Tunnel can change again; use a named tunnel and stable hostname to avoid republishing discovery after a restart.

## Altare CPU tuning and live Markdown, 2026-12-09

`lscpu` on the Altare Xeon E-2388G reported `fma`, `avx`, `avx2`, `avx512f`, `avx512_vbmi2` and `avx512_vnni`. The pinned llama.cpp build (`218c576c8`, GCC 12.2) independently reported `AVX2=1`, `FMA=1`, `AVX512=1`, `AVX512_VBMI=1`, `AVX512_VNNI=1` and `REPACK=1` via `llama_print_system_info`. No SIMD feature was missing or required a rebuild. Existing builds keep native dispatch; new builds explicitly enable CPU repacking.

**Direct-loopback benchmark, 16:17–16:24 UTC.** Same prompt and 64 generated tokens per case, no prompt-cache reuse, one llama process at a time, no browser/tunnel in the path. Native decode excludes prefill; total includes it. CPU is mean cgroup usage during the request as a percentage of one core. RAM is the sampled cgroup peak including load. Altare reported `cpu.max=125000 100000` with a burst allowance; zero cgroup throttled periods and zero OOM kills were recorded across these samples. Observed peaks were below the application's 4 GB target; these are not guarantees for every load.

| Preset and quant | Decode / batch threads | Polling | 105% model limiter | Native tok/s | Total | Mean CPU | Peak RAM |
| --- | ---: | --- | --- | ---: | ---: | ---: | ---: |
| Fast Q5_K_M, old | 2 / 2 | default | on | 2.101 | 32.917 s | 71.84% | 2.902 GB |
| Fast Q5_K_M | 1 / 2 | off | on | 3.770 | 20.219 s | 65.75% | 2.906 GB |
| Fast Q5_K_M | 2 / 2 | off | on | 2.338 | 29.281 s | 77.55% | 2.906 GB |
| Fast Q5_K_M | 1 / 2 | off | off | 3.469 | 19.900 s | 64.56% | 2.900 GB |
| Fast Q5_K_M | 2 / 2 | off | off | 2.505 | 27.918 s | 78.71% | 2.900 GB |
| **Fast Q4_K_S, selected** | **1 / 2** | **off** | **on** | **4.702** | **15.638 s** | **64.55%** | **2.520 GB** |
| Fast i1-Q4_0 | 1 / 2 | off | on | 4.714 | 15.177 s | 63.60% | 2.513 GB |
| Deep i1-Q4_K_M, old | 2 / 2 | default | on | 1.500 | 46.473 s | 83.01% | 2.985 GB |
| Deep i1-Q4_K_M, candidate | 1 / 2 | off | on | 2.161 | 32.630 s | 69.32% | 2.985 GB |

Two decode threads used more CPU while delivering fewer tokens on this host. The with/without comparison does not support a 4× limiter slowdown, so the limiter stays on. `Q4_K_S` and `i1-Q4_0` were effectively tied in this run; `Q4_K_S` is from the same quantization release as `Q5_K_M`. The old Q5 weights are retained for rollback. Deep was measured in isolation, not unlocked for the public UI.

The public chat now renders sanitized GFM Markdown in the active answer on animation frames and keeps unchanged blocks in place. Optional upstream inference is server-side and reuses Chat/Research streaming and cancellation. No real GPU provider was configured on this deployment; no GPU tokens/s claim is made.

Local QA: 74 Python tests, 21 Playwright interaction checks, nine fixture capture checks, and Python, JavaScript and Bash syntax checks passed. The browser fixture verified a growing table and highlighted, still-open code fence before `done`, plus the locked Deep menu. Upstream tests cover Chat, Research planning and citations, and closing the upstream response on cancellation using a fixture.

**Production rollout.** Seven backend files from `44ff621` matched by read-back and Altare accepted the restart at 16:36:45 UTC. Loopback health recovered, but the Quick Tunnel initially returned NXDOMAIN; public `/health` was confirmed at 16:41:59 UTC and `8f8d7f8` published the verified hostname `https://munich-garcia-roles-bestsellers.trycloudflare.com`. Startup `lscpu` flags remained the same, and the live process reported one decode thread, two batch threads and both polling settings at zero. Fast was resident (1.550 GB cgroup memory at readiness); Deep was installed but disabled. Both `deep` and `smart` requests to `/models/switch` returned HTTP 403.

| Public Fast greeting | First answer | Done | Native decode |
| --- | ---: | ---: | ---: |
| Cold | 9.843 s | 12.156 s | 3.88 tokens/s |
| Warm | 1.297 s | 2.453 s | 4.76 tokens/s |

Both greetings skipped search and thinking and completed via the WebSocket. Native decode improved over the previous 2.66/2.81 tokens/s greetings. Cold first-token latency did not improve in this sample. A short greeting's timed decode includes its end token and need not equal the rate of visible WebSocket frames.

**Live Pages Playwright.** The first check still showed Server unavailable during Pages propagation. The rerun used the published discovery file and real tunnel, without mock routes. It confirmed the locked Deep option, a table and highlighted Python while the response was still streaming, 52 token frames, a first answer frame at 5.875 s and completion at 17.250 s. No page errors. Research Take over and Resume each returned HTTP 200; Stop returned HTTP 200 and the queue was idle 0.625 s after the click. That test canceled the Research run instead of measuring synthesis.

## WebSocket and inference update, 2026-12-09

`3da7322` added WebSocket-first chat, animation-frame updates to the active answer, and titled source links in place of raw citation markers outside code. Altare matched the uploaded files by read-back and accepted a restart at 14:57:22 UTC; the replacement tunnel was healthy at 14:57:47 UTC and published via `7e766e9`. SSE and Quick Tunnel event windows remain available if the socket cannot claim a ticket. A claimed socket closes its job on disconnect. Fast is still default, Deep is selectable, and only one model loads at a time.

**Live greeting benchmark.** Times are from before enqueue to the indicated public WebSocket frame, excluding time to switch models. Decode rates come from native llama logs, not WebSocket frame counts. Cold is the first greeting after load; warm is a fresh chat repeating the same greeting.

| Preset | First thinking | First answer | Done | Native answer decode |
| --- | ---: | ---: | ---: | ---: |
| Fast cold | — | 8.109 s | 11.500 s | 2.66 tokens/s |
| Fast warm | — | 1.281 s | 4.015 s | 2.81 tokens/s |
| Deep cold | 19.391 s | 26.985 s | 36.188 s | 1.19 tokens/s |
| Deep warm | 1.344 s | 8.906 s | 14.984 s | 1.48 tokens/s |

The preceding polling benchmark recorded Deep's first answer at 55.000 s cold and 28.828 s warm, with completion at 83.687 s and 43.078 s. Native warm Deep decode was 1.75 tokens/s in that prior run; end-to-end improvement is not evidence of higher native throughput. The live changes reduce prompt work and cap thinking for simple Deep chat at eight tokens. Fast's cold greeting prefills 107 tokens; the same warm greeting prefills one. The native rate and first token vary by prompt, model state and host. Fast's coding follow-up skipped search and produced a correct linked-list reversal: first answer at 2.828 s, done at 54.109 s, native 2.36 tokens/s.

**Published browser.** Playwright observed separate WebSocket frames and the first visible Fast reply at 1.953 s. For two turns Chromium made one discovery request, two enqueue requests and one enqueue preflight. The official Python query completed via the API in 1.265 s and displayed a titled Python.org link without a raw citation marker in Pages. Both a pre-claim API disconnect and a blocked browser WebSocket fell back to JSON windows and finished. These checks do not establish reliable native SSE through Quick Tunnel.

**Research and cancellation.** The architecture prompt streamed real thinking at 13.703 s. Decision 1 timed out at 31.406 s; recovery opened the explicit URL at 31.734 s and read it at 32.078 s. Decision 2 also timed out, at 63.109 s, then synthesis started. The model got the topology and ports right but did not finish the budget: first answer 111.281 s, partial-answer deadline and separately labelled excerpts at 163.094 s, terminal `done` at 163.109 s. This was a planner deadline failure, not an observed malformed JSON response. Live Pages Take over was usable at 1.703 s, a selected article preview arrived at 3.234 s, and steering, Resume and Write answer worked. Stop during native synthesis thinking returned HTTP 200 in 0.391 s; FastAPI reported idle at 0.656 s after the click. The next reply's first answer frame came at 2.093 s. This browser test did not separately time the native slot release.

**Trend quality and final release.** Intermediate trials showed that a real page read was not enough: models guessed on empty search results, Fast mislabeled search counts as views, and Deep repeated caveats after listing actual names. The final broad Search + Read pages route formats up to six source entries directly instead of asking Qwen to rewrite them. The public U.S. Google Trends feed is the fallback if search pages give no ranking; it is constrained to the same read budget and accepts only recent dated items. More specific questions and Research still use model synthesis.

Altare read-back matched `01de588`; restart accepted at 15:28:13 UTC and readiness confirmed at 15:28:45 UTC. `2814ca9` published the replacement endpoint in both discovery fields. For “so what is trending right now?”, the live WebSocket run returned six Trendomap entries on Fast in **2.328 s** and on Deep in **1.813 s**, without model generation for either. The final Playwright check on published Pages exercised the feed fallback: six U.S. search terms and a single titled link, no raw source marker or repeated caveat; first content frame at **1.672 s**, done at **1.704 s**, and answer visible and Send restored by **1.922 s**. Both model choices were enabled and Fast was restored afterward.

**Host samples.** The deployed startup uses `-t 2 -tb 2`, one slot, 4,096 context, `-b 16 -ub 16`, prompt caching, and a model limiter set to 105% of one core. Across the sampled runs the largest cgroup peak was **3,134,029,824 bytes** (3.13 GB); snapshots showed at most one llama process, no OOM events and no increase in CPU throttled periods. The highest observed whole-container average was **87.41% of a core** in approximately 30-second windows against the 125% quota. These are sampled averages, not claims about instantaneous peaks or other workloads.

**Local verification.** 67 Python tests, 21 Playwright interaction checks, and nine deterministic capture checks pass. The browser fixture verifies incremental updates to the same answer node and that raw source markers disappear from prose while code literals remain. Fixture checks are separate from live results.

## Phase 2 release, 2026-12-09

Phase 2 adds idle-switchable Qwen3 presets, up to three model-chosen Research actions, native model thinking, and lead-first page excerpts. The Altare restart for `291b2ec` was accepted at 13:56:20 UTC. Fast was ready on loopback by 13:57:02 UTC. `cabfb5b` recovered Pages discovery at `https://extension-demanding-schedule-radiation.trycloudflare.com`; the prior tunnel returned HTTP 530 and one local resolver briefly cached NXDOMAIN for the replacement.

**Model picker and resources.** `fabded9` moved the picker into the composer beside Send. Playwright checked it on light desktop and dark mobile, including keyboard selection, Escape, outside click, and the loading state. The live Fast → Deep switch took 17.828 s in the previous UI; Deep → Fast took 11.313 s through the composer menu. The Deep process used direct I/O. The cgroup reported a 3,202,433,024-byte peak at 14:14:32 UTC, one llama process, and zero OOM kills or throttled periods in that sample. At 14:16 UTC, after both presets generated answers, Altare removed only the legacy 1,929,903,520-byte Qwen2.5 file. The verified listing retains the 1,257,876,064-byte Fast and 2,497,281,632-byte Deep GGUFs.

**Live responses.** Earlier Phase 2 Fast checks completed `hi` in 11.281 s and `who is your maker` in 5.000 s, without search or thinking. On `291b2ec`, Deep answered `hi` in 77.016 s in Pages (answer token at 55.657 s), also without search. The official Python release check completed in 3.219 s. It cited Python.org for 3.15.3, released December 8, 2026.

**Research misses.** Fast's architecture request showed its first event at 0.828 s and real thinking at 19.250 s. The first decision timed out; recovery read the requested page at 32.359 s. The model chose two more reads (chat UI and GitHub). It streamed the answer at 151.562 s and finished at 187.406 s. It cited the architecture page and got RAM, CPU and disk right, but omitted the ports and GPU constraint. Deep's Dr. Strange request showed thinking at 14.750 s, but its first two planner calls timed out; recovery searched and read Wikipedia. Search had also discovered Marvel and other pages, but the agent did not inspect them. The third decision hit the gather deadline. Synthesis started streaming at 202.829 s and ended at 230.610 s with a misleading partial answer and separately quoted excerpts. Neither result establishes that Deep can reliably complete multi-page Research on this CPU.

**Transport and checks.** The public Quick Tunnel sent SSE headers but no frames before the test client's 18-second read timeout. Pages delivered live activity over JSON event windows. The 56 Python tests, 20 Playwright interaction checks, and nine mock capture checks passed; they do not measure real model speed. The tested native SSE, Research accuracy, and Deep latency are not release passes.

**Live control retest after `8425d0a`.** In Pages on Fast, Take over paused the planner at 1.828 s, the manually selected architecture preview arrived with port 8000 at 3.094 s, and Resume worked. A second pause followed by Write answer returned HTTP 200 and started synthesis at 4.328 s. Stop during that synthesis returned HTTP 200 in 0.344 s; FastAPI reported idle at 0.500 s from the click. The next `hi` reached its first visible token at 1.844 s and completed at 4.844 s without search or browser errors. This retest did not measure native slot release separately or wait for the steered synthesis to complete.

At this earlier 2026-12-09 release, the temporary Quick Tunnel buffered native SSE and Pages used event windows instead. See the WebSocket update for current transport and timing.

## Steerable Research live verification, 2026-12-09

`73066c6` adds one- or two-call Research, early Take over, bounded event delivery and a configurable 20-message default conversation cap. `e0731cd` adds separately cited excerpts when Qwen returns an uncited or unfinished summary. `ab4b042` prioritizes user-selected evidence in the synthesis prompt. Altare restarts were accepted at 12:21:39, 12:31:49 and 12:39:44 UTC after backup and read-back. The final tunnel, `https://reflections-site-buildings-geological.trycloudflare.com`, reported ready and idle at 12:40:21 UTC. Pages discovery (`604a987`) advertises that URL in both fields. No model or CPU cap change; llama uses one slot, `-t 1 -tb 1 -c 4096 -b 16 -ub 16`, `q8_0` KV, cached prompts, and the 85% limiter. Research does not launch Chromium or read server files in production.

**Delivery.** Local direct SSE tests verify the headers, initial padded comment, line-by-line tokens and disconnect cleanup. The real Quick Tunnel opened the response headers at **0.565 s**, but delivered the keepalive, first activity and first token together at **28.634 s**, then `done` at **28.635 s**. The backend reported its first token at 14.550 s; the edge did not forward `X-Accel-Buffering`. Raw SSE over Quick Tunnel is not fixed. Public Pages used bounded JSON event windows and displayed Research activity before generation. One browser session fetched `config.json` once and sent one `/enqueue` OPTIONS request across five prompts. Manual preflights advertised 86,400 seconds; Chromium's own cap still applies.

| Live case | First activity | First answer text | Completion |
| --- | ---: | ---: | ---: |
| API one-shot Python Search | 0.643 s | 0.643 s | 0.784 s |
| Pages Python Search on final tunnel | 0.900 s | 0.900 s | 0.974 s |
| API `architecture.html` (first rollout) | 0.621 s | 37.327 s | 56.481 s |
| Pages `architecture.html` (with citation fallback) | 0.698 s | 41.396 s | 64.302 s |
| Pages Take over, steer, read and resume (before prompt priority fix) | 0.671 s | 39.133 s | 61.091 s |
| Pages Take over, steer, read and Write answer (final rollout) | 0.777 s | 45.330 s | 64.404 s |

**Search.** The official Python.org release page independently confirmed **Python 3.15.3**, released **December 8, 2026**. OpenLens returned that version, date and the exact official link as `[Source 1]`. A separate generic NASA search tried DuckDuckGo and then Yahoo/Wikipedia; retrieval including public URL checks took 1.201 s, and the model took 55.761 s end to end. The five-second retrieval limit is not a five-second answer guarantee. A stalled-provider fixture exercises the full deadline.

**Explicit URL Research.** The browser observed opening at 0.698 s, scanning and an actual excerpt at 0.877 s, and writing at 3.851 s. There was no search or planner call. Qwen took about 37.347 s from synthesis start to its first token. The 60-second synthesis deadline fired at 63.851 s and the job sent `done` at 64.010 s, preserving partial tokens. Qwen wrongly placed the FIFO/web reader under llama-server and did not cite the page itself. The separately cited evidence identifies GitHub Pages → Cloudflare Tunnel → FastAPI on 8000 and its FIFO → llama-server on 8080, and provides 4,096 MB RAM, 1.25 vCPU, 15,360 MB disk and no GPU. That verifies evidence extraction and graceful completion, not the accuracy of the model's own synthesis.

**Take over.** In Pages, Take over was clicked at 0.916 s and the job paused at 1.222 s. Steering and the selected Docs link were acknowledged at 1.412 s and 1.676 s; the architecture excerpt appeared by 2.336 s. Resume was acknowledged at 2.618 s. The optional planner started at 2.624 s and hit its 13-second deadline at 15.636 s. No complete decision JSON was returned, so no decision note was fabricated. The browser finished with citations for both read pages via the excerpt fallback. The earlier prompt packer had dropped the selected source. After the priority fix, the browser previewed the same discovered architecture page with both ports at 3.523 s and Write answer was acknowledged at 3.708 s. Synthesis reported `sources_used: [2]` (the user's selected page) at 3.869 s, without a planner call. Qwen's partial synthesis still needed the cited excerpt fallback; the job emitted `done` at 63.906 s without a page error.

**Stop and host.** In three browser prefill stops, `DELETE` was acknowledged in 0.340 s, 0.384 s and 0.341 s; FastAPI was observed idle in 0.883 s, 0.377 s and 0.389 s from clicking Stop. Native logs show the cancelled slot releasing **1.095 s**, **0.509 s** and **1.096 s** after the cancellation signal (prior release: 9.736 s). The following requests completed; API idle and native release are separate measurements. The first acceptance window sampled a 4,087,791,616-byte peak (3.807 GiB), and the final window sampled 2,997,219,328 bytes (2.791 GiB), with zero OOMs or CPU throttles in those snapshots. This is a bounded smoke test, not a concurrency or 24/7 capacity guarantee.

**Checks and next steps.** 49 Python tests, 19 Playwright fixture interaction checks, nine mock capture checks and syntax checks pass. Live API and Playwright traces use real Qwen and production Pages. Keep the event-window fallback until a stable SSE-capable tunnel is configured. Phase 2 should target prefill latency, the optional planner's deadline misses, and grounded synthesis quality; the current model still sometimes mishandles even a greeting.

## Research Phase 1 live, 2026-12-09

Release `711329c` and discovery update `f97ea5b` are on `main`. Altare's Node template was updated via the files API and restarted at 11:36:59 UTC. The rotated Quick Tunnel returned `status: ok`, `model_ready: true`, and `agent_mode: true`; the public Pages chat used that endpoint without overrides. The model, one thread and slot, and 85% CPU limiter were retained. File tools and Research Chromium fallback remained disabled.

**Direct chat and delivery.** Times are seconds from request submission to first received token and to `done`, or to first visible text and completion in Playwright. Both direct API calls reported `search_skipped: true` despite Search being selected. The Python function correctly reverses the links in place.

| Prompt | API first / done | Playwright first / done |
| --- | ---: | ---: |
| `hi` | 27.357 / 27.358 | 6.370 / 6.702 |
| Reverse a linked list (same conversation) | 29.153 / 29.156 | 29.575 / 29.644 |

The two API requests reached the backend's first-token checkpoint at 21.881 s and 8.771 s, respectively. Native prefill logged 230 new tokens in 21.775 s, then 70 in 8.595 s. This demonstrates prefix reuse in this run, not a controlled cache-on/off speedup. The longer code answer still took longer end to end. The tunnel delivered many frames together rather than when the backend produced them. The standalone API retry also observed batching with uncompressed HTTP/1.1. Cloudflare documents that Quick Tunnels do not support SSE; a healthy `/health` response does not validate live streaming.

Chromium CDP registered one `config.json` GET, one `/enqueue` preflight for seven enqueues, seven preflights on unique `/stream/{job_id}` URLs, and one Stop preflight. The preflights advertised `Access-Control-Max-Age: 86400`. The uncredentialed stream GET still sends `Content-Type: application/json` and can avoid that per-ticket preflight if the header is removed.

**Search freshness.** Playwright received its answer at 29.300 s and completed at 29.302 s. It asserted Python 3.15.2 with `[Source 1]`; [that URL](https://www.python.org/downloads/latest/) redirected during verification to [Python 3.15.3](https://www.python.org/downloads/release/python-3153/), released December 8, 2026. [Source 2](https://www.python.org/downloads/) also listed 3.15.3. The links were real; the rendered answer did not match them. The initial API client timed out after 30 s without receiving a body. The longer-timeout retry had no usable results (0.772 s retrieval), gave the unverified and wrong answer `2.11.0`, and completed at 8.267 s (first token 8.266 s).

**Research in Pages.** The architecture request reached an error at 120.613 s without a token or citation. Qwen produced one valid `web_search` action and one visible, expandable decision note. Step 2 did not yield a usable decision; the bounded fallback read the requested architecture page over HTTP. Step 3 reached the 45 s research deadline (not the four-step cap). Final synthesis reached its separate 75 s limit. The published architecture page describes GitHub Pages/local storage → Cloudflare Tunnel → FastAPI on port 8000 and its in-memory FIFO → llama-server on port 8080, with 4,096 MB RAM, 1.25 vCPU, 15,360 MB disk, and no GPU. The preview was real, but the model did not return that summary.

**Research API retry.** Stream headers arrived at 0.667 s, but the public tunnel held the event body until the run ended. The table uses client receipt times, not backend step start times. The planner emitted two schema-valid actions, but both ran near-identical searches instead of browsing the supplied URL. Neither attempt establishes a JSON syntax failure; a generic unusable-decision status does not distinguish timeout from parsing or upstream failure.

| API receipt | Signal |
| ---: | --- |
| 120.277 s | Step 1 `thinking` / `web_search`: search for the topology and resource budget; query `openlens architecture topology resource budget`. |
| 120.278–120.280 s | Step 2 `thinking` / `web_search`: check the linked documentation; action actually searched `OpenLens architecture topology and resource budget`. |
| 120.280 s | Step 3 started; the 45 s exploration deadline fired before a usable decision. No page was read and no fourth step ran. |
| 120.281–120.287 s | Final synthesis started, delivered 20 token events (first at 120.285 s), then hit the 75 s synthesis deadline and emitted `error`. No `sources` event or `done`; the partial answer did not give the topology or budget. |

**Browser controls.** Take over never became clickable during its 37 s observation window. That request finished automatically in 88.067 s; it read one page and returned an uncited overview, not a completed manual takeover. Stop during a separate active job sent `DELETE` and got HTTP 200 in 0.366 s. The app reported idle on the first health poll 1.164 s after the click; the next chat completed in 16.371 s. The llama log shows the cancelled inference slot releasing 9.736 s after its cancellation signal, so app queue release is not immediate compute release.

**Direct API controls.** Pause was acknowledged at 0.943 s. A selected read was rejected until the planner yielded; at 18.190 s the API accepted the architecture target and the `workspace` event confirmed the excerpt. Resume and finish were acknowledged at 25.967 and 26.840 s. The held stream later delivered `paused`, selected read, and resumed events, but final synthesis failed at 116.994 s without a token or citation. A separate API Stop on an active job acknowledged `DELETE` in 0.353 s and reported idle at 0.664 s from the DELETE start. The next chat completed at 14.146 s (first token 14.145 s).

**Host observations.** The cgroup samples between 11:42:01 and 11:49:04 UTC show a 4,035,325,952-byte memory peak (3.758 GiB), no OOMs or CPU throttles, and average use of about 0.66 CPU cores over that mixed busy/idle window. This does not establish safe headroom with concurrent inference or Chromium.

**Phase 2 priorities:** Move to an SSE-capable stable endpoint, verify authoritative pages for freshness claims, and shorten the planner/final prompts on the 1.25-vCPU host. Log planner deadline, schema, HTTP, and invalid-target failures separately, and measure app cancellation separately from llama slot release. Keep the 4 GB design limit.

## Research Phase 1 development, 2026-12-09

- The local implementation adds opt-in, bounded, read-only research, a live evidence preview, and pause/read/resume/finish controls. Model, llama-server flags, and the published discovery endpoint were not changed. The existing published `/health` reported model and browser ready but did not advertise Research.
- All 37 Python tests pass, including 13 Research cases for the ASGI queue, mocked llama decisions, timeouts, cancellation, multiple page reads, citations, redirect re-verification, and workspace scoping. JavaScript, Python, and shell syntax checks pass. A separate public HTTPS smoke read a GitHub raw documentation excerpt through the new HTTP reader. None validates live Qwen planning.
- Playwright verified the chat with a streamed fixture: Research gating, activity and decision notes, safe page/file previews, manual selection, resume, final citations, and a 390px layout. All 17 existing interaction checks and nine mock UI capture checks also passed. This is not a live Altare inference test.
- For rollout, upload both Python modules, then verify multi-page research, cancellation, and resources on Altare with the current model. Leave `AGENT_CHROMIUM` and server file reads disabled until their deployment prerequisites have been checked. These development checks do not measure live CPU, memory, accuracy, or latency.

## Phase 1 pre-deploy performance pass, 2026-12-09

- The pinned llama.cpp source at `218c576c89c83293a58d2d6169a93c0ec39c8b1a` supports both `--cache-prompt` and `--cache-reuse N`. The local startup enables common-prefix caching explicitly and leaves KV shifting off. The Qwen weights, 4,096-token single slot, q8 KV cache types, `-t 1 -tb 1`, and 85% model CPU cap are unchanged.
- The original 37 Python tests and three additional regression tests pass. They verify one or two prompt-token checks at most, no generation after a second overflow, a static prefix across four Research decisions and the answer, local-answer routing, and CORS preflight max age without new origins.
- Playwright passed 18 interaction checks (including discovery caching, rotation recovery, and custom endpoint isolation), nine capture checks, and a separate streamed Research fixture covering takeover, selected read, resume, citations, mobile layout, and direct chat. All browser inference was mocked.
- The published `/health` reported `model_ready: true` and did not advertise Research. No deployment, real Qwen Research inference, live cache-hit count, latency, or Altare cgroup CPU/RAM measurement was made for this pass.

## Verified deployment

- Public repository: https://github.com/gsor56/openlens. Pages: https://gsor56.github.io/openlens/. FindFlower-style implementation published as 2535edd. GitHub Pages build and GitHub Checks both succeeded. Browser confirmed published Inter/16px/near-white styles and current discovery endpoint.
- Altare console/API access, remote file deployment and startup verified. Node template uses manual API file deployment, not native Git push-to-deploy.
- Host allocation:4096MB RAM,125%CPU,15360MBdisk,Singapore,noGPU. Runtime cgroup reports4,724,461,568-byte limit; keep conservative4GB design budget.
- llama.cpp compiled at218c576c89c83293a58d2d6169a93c0ec39c8b1a. Model downloaded only on server:Qwen2.5-3B-Instruct-abliterated Q4_K_M,1,929,903,520bytes; SHA256 c771d34ef5ad81f3a2ffb44a747c61de35b7ea2cc1fa522d9613e872a6dfe9eb.
- Actual flags:4096context,two threads,one slot,q8_0caches,no mmap. Pinned llama removed --no-mmap; equivalent --load-mode none used. Rejected old flag corrected before readiness verification.
- User-space Chromium installed; real smoke passed. Model/API health HTTP200, ready and browser available true.
- Current temporary endpoint:https://years-highlighted-voters-logos.trycloudflare.com. Can rotate; verify /health before reuse.
- At17:33:25UTC cgroup memory2,574,827,520bytes,peak2,818,117,632,zeroOOM/OOMkill,CPUquota125000/100000. Snapshot is not a sustained-load benchmark.

## Live model evidence

Public HTTPS enqueue/SSE produced token events and completed in13.297seconds,firsttoken12.265seconds,30outputcharacters. Requested exact phrase was present but extra text meant strict exact-output assertion FAILED. This proves streaming/completion, not exact instruction following. Live web retrieval PASSED: three public sources, 245 generated characters and an inline citation. First token 104.812 seconds; completion 105.125 seconds. This verifies retrieval and cited streaming, not citation accuracy or that every source received a full browser read.

Published browser smoke: accepted consent, disabled web, submitted a short arithmetic question. Health/enqueue/stream returned HTTP 200; answer rendered and composer returned to Send. Model emitted a literal [Source N] prefix without sources despite instructions. This is an observed citation hallucination; do not treat citation formatting alone as evidence.

## Interface and tests

Latest reference is user's FindFlower bare bone style. See [DESIGN_REFERENCE.md](DESIGN_REFERENCE.md). Earlier videos are superseded. Interface captures use deterministic API fixtures, not live model output. Final FindFlower-style captures passed nine UI checks: consent, queue, Markdown, source links, settings and mobile overflow. Zero console errors or failed requests. Additional checks covered all three pages at 390/700/1440px, visible composer, theme circle and menu Escape/focus.

All twelve backend integration tests against mocked llama HTTP pass. Python compilation, Bash syntax and JavaScript syntax checks pass. Final UI checks pass as detailed above. Consent explains modified refusals,limitations,privacy,lawful-use responsibility; no claim of legal immunity.

## Operational limits

- No uptime guarantee. Temporary tunnels,sharedCPUhosting and external search can fail.
- DuckDuckGo returned challenges/noresults locally; explicit Yahoo/Wikipedia fallback added. Sources do not eliminate hallucinations.
- URL checks do not fully prevent DNS rebinding. Production needs network egress restrictions and abuse controls.
- Prompts travel to selected backend and derived searches to thirdparties. Local history is not encrypted.
- Keep temporary source until publication verified. Administrative tokens stay in private control workspace.
## Search latency, quality and softer chat revision

The user confirmed slowness occurs with live search. Kept the existing 3B model and resource flags. Removed the default second model call for query rewriting. Search now has one 12-second total budget including URL/DNS checks, a three-second primary-engine allowance, two compact 450-character excerpts, and explicit fallback. Optional page reading is OFF by default and attempts one page under a 12-second budget. The server emits phase timings and article-versus-excerpt metadata. These are configuration bounds, not a guarantee of total answer latency or lower peak CPU.

Greetings, model identity and clear coding requests skip search unless an explicit search/current-information request overrides that routing. System policy distinguishes the app (OpenLens, by gsor56) from Qwen2.5-3B-Instruct-abliterated. Citation instructions are only included when sources exist. This is tested request construction, not a claim the real model can no longer hallucinate. Previously incorrect saved conversations remain visible; start a new conversation when retesting.

Chat follows the new video: centered empty-state greeting/composer, bottom-docked composer after submitting, softer surfaces, restrained transitions and Save chat. Enter during a running response no longer cancels it. Explicit Stop still sends DELETE. Failed/cancelled assistant turns and their paired user turns are omitted from future model context. Individual conversations can be deleted with confirmation; deletions persist after reload, and deleting the active conversation returns to the empty view.

Added a searchable Topics index and 25 separate useful topic outlines, clearly marked unwritten. All 25 links and desktop pages checked; mobile index fits. Capture QA nine checks passes, zero console errors/failed requests against fixtures. Deletion checks pass for cancelled confirmation, inactive deletion preserving the active chat, active deletion resetting the view, and persistence. Backend 18 tests pass in 15.853 seconds; Python/JS/Bash syntax passes.

### Deployment interruption

At approximately 17:58 UTC, Altare accepted uploads of backend/server.py and backend/status.py and accepted a restart signal. Since then the prior Quick Tunnel returns Cloudflare 1033; Files API reads time out or return HTTP 502. Control-plane list/details still respond, but the sg-sgp03 node HTTPS address was unreachable from the workstation. Subsequent documented API start requests timed out (15 and 25 seconds), without a confirmed queued/started response. Root cause is unverified: do not claim either application failure or platform outage as established.

New live speed, quality and CPU measurements are BLOCKED by this connectivity failure. Earlier successful health/model/browser results describe the previous runtime only. config.json reports recovering. No model swap, resource increase, reinstall, kill, token exposure or data deletion was attempted. Next agent: use the private control .env and documented Altare API to recheck node/file access, read bootstrap/tunnel/status, confirm the uploaded revision, publish the new tunnel, then run scripts/live_smoke.py ENDPOINT --web (fast default) and --web --deep-read separately. Verify greeting, exact model identity and a simple HTML request in a fresh chat. Do not claim success from mocked tests.

## Recovered runtime and measured results, 18:17 UTC

Altare API file access returned and the user reported the server back. Verified the uploaded optimized backend, then deployed the latest CPU-limited startup through the Files API and restarted. New public tunnel is https://smtp-collectors-throw-eos.trycloudflare.com; config.json updated after model-ready health passed. No root-cause claim is made for the prior outage.

Per latest user request, normal-chat CPU is prioritized over maximum token speed: one inference thread, one batch thread, OMP_NUM_THREADS=1, model CPU budget85% of one core enforced by backend/cpu_limit.py. All original context/no-mmap/cache/queue guards remain. Runtime diagnostics show one llama process plus limiter/API/tunnel. Whole-container CPU averaged74.34% and83.27% over consecutive30second windows during the real greeting/identity/HTML/search test sequence. These averages do not establish an instantaneous peak limit, and optional Chromium work remains outside the model limiter. Memory snapshot3,018,260,480bytes, zeroOOM/OOMkill.

Real HTTPS results: greeting13.343s; identity9.360s, namedQwen2.5-3B-Instruct-abliterated/AlibabaCloud without fakecitation; simpleHTML15.500s, validminimaldocumentwithHelloheading. DefaultliveNASAsearch27.984s,firsttoken27.281s,2realsources,correctexpansionwith[Source1]. Measuredsearchphase805ms,queryprep1ms,contextprep13ms,model-first-token21.818s. This compares with the earlier105.125s page-readingrequest, but is not an identical-workload benchmark because page reading now defaultsOFF. An intermediatefastcheckbeforequerycleanupfoundnosources andfailedgrounding; cleanupremovedcitationinstructionsfromsearchquery,andthefinalrequestretrievedsources. No test failure was hidden.

See PERFORMANCE.json for exact metrics and phase values. All21localtests(19backend+2CPUbudget) pass; earlier9UIcapturechecks and25topicchecks pass. Live quality sampling demonstrates those particular answers improved; it does not eliminate hallucinations. The current site includes soft dynamicchat,individualdeletion,and25topicoutlines.

## Published connection repair

The Server unavailable message was reproduced while Pages still served the old pre-restart tunnel. Pages/Checks passed for820cba1, which publishes the healthy replacement. Playwright reloaded the public chat and observed Connected. Added refresh of shared discovery on periodic health checks and window focus, while idle; two browser scenarios verified an already-open tab adopts a rotated shared URL and an explicit custom endpoint is preserved. Active requests keep their original endpoint. A future unavailable message can also indicate a real host/tunnel failure; discovery refresh does not guarantee uptime.

## Status page verification, 2026-12-09

Before this release, the public `https://gsor56.github.io/openlens/status/` returned HTTP 404. The configured tunnel, `https://smtp-collectors-throw-eos.trycloudflare.com`, returned HTTP 200 from `/health` with `model_ready: true`. Playwright loaded the draft assets under the Pages origin, using the published `config.json` and the real, unmocked health endpoint. The draft displayed **Server is up**.

Serving the draft on an arbitrary local port reproduced **Unable to verify**: Chromium blocked the health response because that origin was not allowed by CORS. At 08:37:48 UTC, serving the same draft on `http://127.0.0.1:8765` returned HTTP 200 for the page and the live health probe, with the matching CORS response header. The draft displayed **Server is up** without page errors. No backend settings or runtime flags changed; this was a readiness check, not a live inference test.

Release QA covered the menu-only directory and 25 individual guides, the redesigned footer, the centered Stop button, the quiet chat header, the assistant dot and its five-tap Easter egg, and reduced motion. Playwright passed 16 interaction checks and nine mock UI capture checks. Status fixtures covered all three live states, invalid health payloads, bundled history fallback, JSON download, and 390px layout. A static check passed for 551 local navigation and asset targets across 29 pages.

All 24 backend, CPU-budget, and monitor tests passed in a standalone run. The existing cancellation test hit its two-second limit during concurrent browser QA, but passed in the full standalone rerun. JavaScript, Python, and shell syntax checks passed. The monitor tests cover creating history, appending samples, and keeping the retention file compact enough for the GitHub Contents API. Production verification is separate from these test fixtures.

The status timer now preserves a recent observation across refreshes in the same tab. It resumes only when a fresh check confirms the same state less than 65 seconds after the previous check. Playwright kept the original timestamp across an actual reload against the live API in the local preview; 17 fixture interaction checks passed, including ignoring a stale saved observation.

## Shared endpoint rotation, 2026-12-09

The tunnel log recorded a new Quick Tunnel at 09:42:11 UTC. The previous published hostname returned HTTP 530, while `https://updates-scheduled-nature-got.trycloudflare.com/health` returned HTTP 200 with `model_ready: true` and allowed the Pages origin. Playwright reproduced the error with the old address and connected when only discovery was replaced. The release updates both discovery fields without a server restart or runtime flag changes. This is still a temporary URL; deploy a named tunnel on a stable hostname to avoid republishing after rotations.
