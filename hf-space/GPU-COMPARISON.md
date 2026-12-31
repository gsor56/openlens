# GPU comparison for the official checkpoint grant

These capacities describe the requested hardware classes, not measured OpenLens performance. Confirm the exact board and grant availability with Hugging Face before deployment.

| Accelerator | VRAM | Relationship to 113.65 GB official checkpoint | Proposed role |
| --- | ---: | --- | --- |
| NVIDIA L40S | 48 GB | Raw safetensors exceed VRAM by about 65.65 GB | Primary request for one-slot quantized/offloaded feasibility pilot |
| NVIDIA A100 large | 80 GB | Raw safetensors exceed VRAM by about 33.65 GB | Alternative if grant team has it and measured pilot needs more capacity/bandwidth |
| NVIDIA RTX PRO 6000 Blackwell | 96 GB | Raw safetensors exceed VRAM by about 17.65 GB | Alternative subject to exact grant-host and runtime confirmation |

No listed single GPU can hold the full original checkpoint file in VRAM. That does not rule out quantized weights or CPU/host offload, but those are separate inference representations with their own quality, latency, host RAM, and storage requirements. Request the L40S first, run one controlled configuration, and publish measured limits; do not promise full-precision fit or 1M context. Ask the grant team before changing the requested accelerator.

Historical model-memory calculation retained as a separate reference, not evidence for this target: a different public card reported 22.5 GB GPU usage at 32K, one slot, while retaining an 11.5 GB n-gram table on SSD/off-GPU. 48 - 22.5 = 25.5 GB nominal difference. This does not describe official Qwen4.

HF hardware reference: https://huggingface.co/docs/hub/spaces-gpus. The current public hardware listing includes L40S 48 GB, A100 large 80 GB, and RTX PRO 6000 96 GB; generation/board identity should be verified when grant hardware is assigned.
