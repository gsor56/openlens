# Public Gradio Space and grant GPU architecture

## Account and Space

The primary deliverable is a public interactive Gradio Space on the developer's existing Hugging Face account, before a grant application. The account owner reports an age greater than 30 days, eligibility for free Static Spaces and up to two free Gradio Spaces on ZeroGPU, no PRO, and no ability to create paid Docker Spaces. The Space uses Gradio SDK metadata and no Docker build. The free Space is a product showcase; it does not download model files or claim free inference for the 35B checkpoint.

The Gradio UI embeds the live OpenLens chat so visitors can try the current product and existing working routes. It clearly states that live replies and their tok/s/TTFT telemetry belong to the selected production route. The official Qwen4 grant target remains pending until a dedicated GPU is awarded, provisioned, and verified. Context table values for that checkpoint stay explicitly unmeasured.

## After grant provisioning

Visitor -> public Gradio Space -> live OpenLens workspace
Visitor -> Gradio grant-model panel -> per-user guardrails -> official Qwen4 runtime -> remote Space storage
Gradio grant-model panel -> named mini-tools with bounded inputs
Gradio page -> public aggregate benchmark table

The public Gradio Space remains the front door and the same Space receives grant hardware. Do not replace this with a private backend API pitch or a Docker Space. Do not change production OpenLens routing as part of the grant package. Existing working models/routes remain available until a grant GPU and the official checkpoint are verified in production.

The official checkpoint is Qwen/Qwen4-35B-A3B at revision c93e56b88723044caa5fb44d752795e41f7a0cc8, Apache-2.0. Its 33 safetensors shards total 113,646,722,552 bytes. Keep original source identity pinned; any runtime quantization is a documented inference representation, not a substitute source checkpoint. The implementation must validate shard list, revision, license and remote storage before enabling retrieval. Never fetch these weights onto the developer's PC.

## Cost and abuse controls

- Request provider-configured sleep after 20 minutes idle (acceptable request range 15–30 minutes) and verify its actual billing behavior.
- Start one worker and one generation slot. Bound one active generation per session and use both per-IP and per-session windows; initial cap 10 requests/minute per bucket, with a small global cap.
- Cap body at 32 KiB, user text at 24,000 characters, output at 1,024 tokens, and set bounded prompt/model deadlines.
- Keep an operator stop control and grant quota. No client can set a model path, process command, hardware setting, or secret.
- Public visits may wake a sleeping Space before app authorization. Ask the grant team for wake controls and disclose residual exposure.
- Do not claim the application's idle timer stops provider billing.

The current adapter prototype enforces the 10 requests/minute per-IP and session caps, one active generation globally, body 32 KiB, 24 user messages, 24,000 characters, and 1,024 output tokens. The prototype stays disabled until official-model inference support is implemented and verified.

## Baseline safety

Use a direct developer system prompt with no scolding, hard-line patterns only for clear severe abuse, validated named tools, timeouts, output caps and report/stop controls. The goal is fewer false-positive refusals on legitimate engineering and security work while blocking overt harmful abuse. Pattern checks are intentionally narrow and incomplete; they are not a guarantee. Never make shell/VM functions available to the public inference container. The live VM remains a separate owner-key-protected sandbox.

## Measurement and production boundary

The Hub page reports live product telemetry only when observed, and identifies its route. Grant model metrics remain blank/not measured until the official checkpoint serves the turn. Record cold and warm TTFT, total time, completion tokens, tok/s, peak GPU and host memory, context, quantization, disk/cache, success rate, sleep/wake, and cancellation. Progress through 16K, 32K, 128K, 256K, 512K, and 1M; positional capacity alone is not evidence of fit.

The official checkpoint's full safetensors footprint is 113.65 GB. The requested L40S has 48 GB VRAM, an A100 alternative has 80 GB, and RTX PRO 6000 Blackwell alternative has 96 GB. None holds the full raw checkpoint in VRAM. A quantized/offloaded configuration requires a separate measured feasibility result. Keep every existing production route until the new GPU and target model pass verified production checks and a separately approved rollout.
