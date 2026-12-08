# OpenLens build status

Updated 2026-12-08, 23:12 IST. FindFlower-style implementation published and verified.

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
