---
title: OpenLens
emoji: 🔭
colorFrom: blue
colorTo: indigo
sdk: gradio
sdk_version: 6.33.1
app_file: app.py
license: mit
short_description: Open developer workspace and Qwen4 feasibility explorer.
---

# OpenLens

**An open-source workspace for building.** OpenLens brings a Notion-style knowledge workspace, sandboxed cloud VM, web-grounded research, and modular mini-tools together in a free, ad-free developer environment. The project is MIT licensed.

We focus on one flagship open-weight model at a time, starting with the official Apache-2.0 [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B) and upgrading as the open-source frontier moves.

## Explore the Space

- **Overview & Mission:** explore the live OpenLens workspace and its developer-first goals.
- **Feasibility & Context Explorer:** inspect the official checkpoint source footprint, accelerator comparisons, and architecture-derived FP16 KV-cache estimates. Estimates are explicitly separated from measured results.
- **Architecture, Traffic & Guardrails:** review the proposed idle-sleep, turn-based capacity, rate, request-size, and abuse-control policies.
- **Benchmarks & Roadmap:** see what has been verified and what awaits grant hardware.

## Inference status

This Space does **not** run Qwen4 inference and downloads no model weights. A disabled ZeroGPU compatibility callback is registered for startup; it is never invoked automatically and does not load a model. The embedded OpenLens chat uses its existing selected production route; replies and any tok/s or TTFT telemetry belong to that route. Qwen4 throughput, latency, memory, and context benchmarks remain pending until grant hardware and a supported runtime are verified.

The public model repository lists 33 safetensors shards totaling 113,646,722,552 bytes. None of the requested single GPUs can hold that raw source footprint in VRAM. Quantization or host offload may change runtime memory use, but its fit and quality have not been measured. The KV-cache explorer shows a formula-based FP16 estimate from published architecture fields, not measured allocation or proof that a context fits.

## Project links

- Website: [openlens.cv](https://openlens.cv)
- Source: [github.com/gsor56/openlens](https://github.com/gsor56/openlens)
- Official checkpoint: [Qwen/Qwen4-35B-A3B](https://huggingface.co/Qwen/Qwen4-35B-A3B)
- Feasibility notes: [model memory and context](https://github.com/gsor56/openlens/blob/main/del/hf-space/MODEL-FEASIBILITY.md) · [GPU comparison](https://github.com/gsor56/openlens/blob/main/del/hf-space/GPU-COMPARISON.md)
