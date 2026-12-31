# Free Gradio showcase and grant deployment guide

## Before the grant

1. Confirm current account eligibility in Hugging Face settings. The developer reports an account older than 30 days and access to free Static Spaces and up to two free Gradio Spaces on ZeroGPU; do not assume this report guarantees current eligibility. No PRO or paid Docker Space is available.
2. Create a public Space using the supplied Gradio package and its sdk: gradio metadata. Do not choose Docker or paid hardware. The Space embeds the live OpenLens chat, explains the flagship strategy, and labels its production telemetry as belonging to the actual selected route.
3. Show official Qwen4 context benchmarks as not measured. The app must not fabricate replies, throughput, TTFT, or memory values. It does not download any weights.
4. Submit the grant application personally only after guardian review. This package does not submit it. Request a time-limited 1× L40S 48 GB provision for this same public Space; list A100 80 GB and RTX PRO 6000 Blackwell 96 GB as alternatives.

## On-demand compute after grant approval

Ask Hugging Face to provision the accelerator on demand and set provider sleep after 20 minutes idle (within 15–30 minutes). Verify the provider's sleeping state stops compute billing, set a hard grant quota, and confirm whether public visits wake the GPU before application authorization. Keep the app's one-slot and per-user limits enabled. If the grant cannot configure these controls, do not expose public inference until the grant team approves a workable policy.

## Before enabling official-checkpoint inference

1. Confirm the exact public model revision, Apache-2.0 license, architecture/runtime support, and official 33-shard 113,646,722,552-byte footprint.
2. Select an inference representation compatible with grant restrictions. If quantized, record the source checkpoint, quantization method, output artifact provenance, quality checks, and exact runtime. Do not imply all original weights fit on the requested GPU.
3. Implement and fixture-test a dedicated Gradio inference handler for the official model. The existing API adapter prototype is disabled and is not a working loader for the official safetensors checkpoint.
4. Download only within the remote grant Space after approval; pin immutable revision and verify all shards. Never download model weights locally.
5. Begin at 16K context and one slot. Measure cold/warm latency, TTFT, output token count/tok/s, host/GPU peak memory, disk/cache, cancellations, and sleep/wake. Progress upward only with repeatable headroom.
6. Keep the public OpenLens production models/routes as they are until official model inference has passed a separately approved production verification and rollout.
