# OpenLens build status

Updated 2026-12-08, 23:48 IST. Backend recovered; CPU-limited runtime and revised search verified live. The recovery results below supersede the earlier interruption.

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
