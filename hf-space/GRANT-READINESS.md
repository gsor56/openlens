# Hugging Face GPU Grant readiness

**Status: public showcase uploaded and running; grant model pending.** The public Space is https://huggingface.co/spaces/urINSANX/openlens. The latest package revision was confirmed on the Hub and the Space runtime reported RUNNING. Playwright verified its four tabs and interactive accelerator/context explorer. Its embedded chat is the existing production workspace and does not claim to run Qwen4. No grant was submitted, no paid GPU activated, and no model weights downloaded. Existing OpenLens production model routes remain unchanged.

## Product positioning

OpenLens is an MIT-licensed, open-source agentic developer workspace combining a Notion-style knowledge workspace, sandboxed cloud VM execution, web-grounded research, and modular mini-tools. It focuses on one flagship open-weight model at a time, running the strongest open-source model available and upgrading as the frontier moves. The grant target is the official Apache-2.0 Qwen/Qwen4-35B-A3B checkpoint.

The user-facing positioning is a high-autonomy, low-friction developer environment with lightweight baseline guardrails. The system aims to avoid false-positive refusals and lecturing on legitimate coding, debugging, systems, security, and research while blocking clear-cut harmful abuse. The small adapter patterns are not comprehensive safeguards.

## Account and Space plan

The developer reports their account is over 30 days old and eligible for free Static Spaces and up to two free Gradio Spaces on ZeroGPU. They have no Hugging Face PRO and cannot create paid Docker Spaces. The public interactive Gradio Space embeds the existing live OpenLens workspace and includes architecture-derived estimates with explicit caveats. Its UI attributes existing production telemetry by route and shows official-checkpoint performance as not measured. It downloads no model weights and does not claim free ZeroGPU can run Qwen4.

The Community GPU Grant asks Hugging Face to provision dedicated hardware for that same public Space: primary 1× L40S 48 GB; alternatives A100 80 GB or RTX PRO 6000 Blackwell 96 GB. Request provider-configured sleep after 20 idle minutes, hard grant quota, one global inference slot, strict queuing, and per-IP/session limits. The 20-minute sleep and grant-model controls are requests/targets, not currently active Qwen4 service behavior. Verify actual billing sleep and public wake behavior with Hugging Face.

The runnable Gradio package is under gradio-app/. The older hf-space/app.py remains a disabled API adapter prototype; official-checkpoint inference is deliberately blocked until a Transformers/official-safetensors handler is implemented and verified. No private-backend-API migration is part of the grant pitch.

## Model and memory evidence

Official repo: Qwen/Qwen4-35B-A3B, revision c93e56b88723044caa5fb44d752795e41f7a0cc8, Apache-2.0, public and ungated in the metadata checked 2026-12-16. The model repo contains 33 safetensors shards totaling 113,646,722,552 bytes. The config reports a 1,048,576 positional maximum, 40 layers, hybrid linear/full attention, and recurrent/indexer components. No model weights were downloaded locally.

That 113.65 GB source checkpoint exceeds L40S 48 GB, A100 80 GB, and RTX PRO 6000 96 GB VRAM. All are smaller than the raw source weights; a quantized and/or host-offloaded runtime needs its own measured quality/performance/memory validation. Do not claim the full checkpoint fits or that positional maximum equals usable context. Test 16K, 32K, 128K, 256K, 512K and 1M progressively on grant hardware, starting 16K/one slot.

Preserved historical memory math for context: a previously reviewed different public artifact estimate was 22.5 GB GPU at 32K plus an 11.5 GB n-gram table on SSD/off-GPU, or a nominal 25.5 GB difference versus 48 GB. This is not a measurement or estimate for the official checkpoint.

## Grant and account restrictions

The developer is a 15-year-old student in India and cannot afford recurring infrastructure. Guardian review is needed for account, public data and grant terms. No PRO purchase, paid resource, billing change, application submission, external message, production rollout, or local model download is performed by this work.

## Checks and blockers

Official model API metadata, config, and Apache license text were checked through public read-only browser requests. The 33-shard total is the sum of public file metadata; no shard bytes were fetched. The uploaded Gradio package passed local syntax and mocked-startup checks; live Playwright verified its tabs, estimate controls, and public runtime. Remaining blockers: confirm account eligibility and grant terms with Hugging Face; implement the official model handler; obtain grant hardware; measure model feasibility, sleep/wake, and live inference; and separately approve any production migration.

**Recommendation:** GO for upload of the free showcase package after local Gradio verification; NO-GO for official-checkpoint inference, grant hardware activation, or production migration until the listed checks pass.
