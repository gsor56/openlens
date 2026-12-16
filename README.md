# OpenLens

OpenLens is an MIT-licensed, free and ad-free workspace for developer work. Write and organize notes, search the live web, run tasks in a sandboxed cloud VM, and use small developer tools in one place.

## One flagship model

OpenLens focuses on one flagship open-weight model at a time: running the strongest open model available and upgrading as the field moves. The current grant target is the official Apache-2.0 [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B). Qwen4 inference is not live yet. Existing production routes remain available until the target model and a funded runtime are verified.

The project aims for direct, low-friction developer help with lightweight baseline abuse controls. It is designed to avoid unnecessary refusals on ordinary engineering and security work while blocking clear severe abuse. The pattern-based controls are limited and are not a complete safety system.

## GPU workflow

The proposed grant runtime requests provider-managed sleep after 20 idle minutes, one generation slot with a queue, and per-user request and token limits. Each model turn holds the slot only during token generation. The agent releases it while web search, VM commands, or mini-tools run, then queues the next model turn. KV-cache prefix reuse may reuse eligible workspace context when supported; its behavior and isolation must be tested on the selected runtime.

These GPU controls describe the grant proposal and runtime targets. They are not active Qwen4 service guarantees. The project will publish real Qwen4 tok/s, TTFT, memory use, and context results on the [public Gradio showcase](https://huggingface.co/spaces/urINSANX/openlens) once a supported model runtime and grant GPU are verified. The current Space shows architecture-based feasibility estimates and the existing OpenLens workspace; it does not claim to run Qwen4.

## Use OpenLens

- Website: [openlens.cv](https://openlens.cv)
- Chat: [openlens.cv/chat](https://openlens.cv/chat/)
- Architecture: [openlens.cv/architecture](https://openlens.cv/architecture/)
- Live status: [openlens.cv/live](https://openlens.cv/live/)
- Gradio showcase: [Hugging Face Space](https://huggingface.co/spaces/urINSANX/openlens)
- Source: [github.com/gsor56/openlens](https://github.com/gsor56/openlens)

Chat history stays in the current browser. OpenLens does not add persistent cross-chat memory. The selected backend receives each prompt and the context needed for that turn; review the privacy and license details before connecting another endpoint.

## Development

The frontend is static HTML, CSS, and JavaScript. The API and worker sources are in backend/ and the worker directory; topic pages come from docs/guides/ and scripts/build_topics.py.

From the project directory, use an existing Python environment to run:

    python scripts/build_topics.py --check
    python scripts/check_links.py
    python -m unittest discover -s tests -v

The browser tests use fixtures unless a check is explicitly labeled live. A passing fixture does not verify a live model route.
