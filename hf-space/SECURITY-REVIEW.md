# Lightweight baseline safety and security review

## Product behavior

OpenLens aims to provide a high-autonomy, low-friction developer environment with lightweight baseline guardrails: avoid false-positive refusals and lecturing on legitimate coding, debugging, systems, security research, and creative workflows, while blocking clear-cut harmful abuse. The direct system prompt asks for concise, useful help and a brief refusal with safe redirection only when requests cross a severe-harm boundary.

The prototype safety module implements a small explicit set of hard-line abuse patterns. It does not categorize ordinary security research as disallowed, and tests cover benign engineering/security prompts alongside narrowly targeted harmful asks. The rules are intentionally incomplete and do not replace review, provider terms, or a comprehensive abuse system.

## Request controls

- Require server-side bearer authentication for the API adapter; never expose its secret in browser code.
- Limit body size to 32 KiB, conversation to 24 messages and 24,000 characters, output to 1,024 tokens by default, and apply request/generation timeouts.
- Enforce one active inference request globally and per-IP plus per-session rolling rate caps (default 10 requests/minute each; configurable with a hard ceiling).
- Derive client IP from the immediate ASGI peer. Do not trust arbitrary X-Forwarded-For. If deployed behind a proxy, configure and verify trusted-proxy handling before relying on per-IP enforcement.
- Keep limiter state in process memory, prune expired buckets, do not persist identities, and run a single application process unless limits are moved to shared storage.
- Cancel upstream generation on disconnect, suppress prompt logging, return generic upstream errors, and provide an operator stop switch.

The public Gradio showcase embeds the existing live workspace. Current production routes and their current safeguards remain intact. The grant-pending Space does not offer direct model inference or arbitrary host shell/VM access. The separate OpenLens cloud VM remains sandboxed and owner-key protected.

## Privacy and cost controls

Do not add persistent cross-chat memory. The embedded workspace applies its existing route/provider data flow; the Gradio Space must label this clearly. Do not promise zero retention without checking the provider's current policy. Publish a safety contact and abuse-reporting path before direct public model inference.

Request provider-side on-demand GPU with sleep after 20 idle minutes (target range 15–30 minutes), a strict grant quota, and one global inference slot. Verify provider billing state while asleep. An application idle timer is not proof of billing suspension. Visitors may wake a public Space before app-level checks; request provider controls and disclose this risk.

## Remaining review before inference

Implement and fixture-test official-checkpoint loading, quantization/offload configuration, shard integrity, streaming, cancellation, trusted proxy identity and per-user limits. Review dependencies and Gradio settings. Test grant hardware sleep, wake, stop, storage, concurrency, and memory. Confirm the actual data-retention statement and report/response procedure. Local tests are not a live security assessment.
