# Official Qwen4 checkpoint and context feasibility

## Verified source checkpoint

The grant target is the official Qwen/Qwen4-35B-A3B repository, immutable revision c93e56b88723044caa5fb44d752795e41f7a0cc8. Public Hugging Face model metadata reports Apache-2.0, not gated, and 33 safetensors files totaling 113,646,722,552 bytes (about 113.65 GB). The license file and model config were fetched as small public metadata/text only. No weight shards were downloaded. Manifest: model-manifest.json.

The configuration reports Qwen4MoeForConditionalGeneration, model type qwen4_moe, 40 layers (30 linear attention and 10 full attention), two KV heads, 256 head dimension, and max_position_embeddings 1,048,576. It includes recurrent linear-attention state, an indexer cache, vision components and a multimodal processor. A position limit is not a runtime context guarantee.

## Weight and memory implications

The official safetensors footprint exceeds all requested accelerator VRAM capacities: 113.65 GB versus L40S 48 GB, A100 80 GB, and RTX PRO 6000 Blackwell 96 GB. The full original safetensors weights cannot all reside in any one of those GPUs' VRAM. A feasible grant test must select and document a supported in-memory quantization and/or host offload strategy, and measure end-to-end memory, speed, and quality. Preserve the official checkpoint as source provenance even if its runtime representation is quantized.

Historical memory math retained for context only: a previously reviewed, different GGUF artifact had a public card estimate of 22.5 GB GPU memory at 32K and one slot, with an 11.5 GB n-gram table on SSD/off-GPU. The arithmetic difference from an L40S 48 GB was 25.5 GB. Those numbers are not measurements or estimates for official Qwen4 and must not be used to claim its fit.

## Context validation matrix

| Context | Evidence for official checkpoint | Grant validation before any claim |
| --- | --- | --- |
| 16K | Not tested on grant hardware | Establish supported quantization, slot allocation, peak VRAM/RAM, latency and quality |
| 32K | Not tested; historical 22.5 GB figure belongs to a different artifact | Measure exact runtime, source revision, quantization and peak memory |
| 128K | Configuration position metadata alone is insufficient | Complete prompt, assess prefill time, allocation, latency and quality |
| 256K | No official-checkpoint run recorded | Repeat end-to-end under a documented resource cap |
| 512K | Research target only | Prove memory allocation, completion, useful latency and quality |
| 1M | Positional metadata lists 1,048,576 | Ambition only; no fit, completion, latency, or quality result exists |

Progress from 16K upward with one slot and measured headroom. For each run record cold/warm state, exact prompt and generated token counts, TTFT, total time, native decode tok/s, GPU peak, host RSS, storage, failures and quality rubric. Separate configured positional capacity, successful allocation, completed generation and task quality.

## Runtime and source references

The official repository identifies Transformers and the safetensors format; its config declares a future Transformers version, so runtime compatibility must be checked at grant time. Do not assume the older GGUF/llama.cpp path supports this official checkpoint. Lock dependencies and runtime commits only after validating official architecture support on authorized grant hardware.

Public sources checked 2026-12-16: https://huggingface.co/Qwen/Qwen4-35B-A3B, https://huggingface.co/api/models/Qwen/Qwen4-35B-A3B?blobs=true, https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/config.json, and https://huggingface.co/Qwen/Qwen4-35B-A3B/raw/main/LICENSE.
