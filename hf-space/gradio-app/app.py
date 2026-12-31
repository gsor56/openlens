"""OpenLens public showcase; Qwen4 inference remains grant-pending."""
from __future__ import annotations

import gradio as gr
import spaces

WORKSPACE_URL = "https://openlens.cv/chat/"
MODEL_URL = "https://huggingface.co/Qwen/Qwen4-35B-A3B"
CONFIG_URL = f"{MODEL_URL}/blob/main/config.json"
SOURCE_SIZE_BYTES = 113_646_722_552
SOURCE_SHARDS = 33
FULL_ATTENTION_LAYERS = 10
KV_HEADS = 2
HEAD_DIM = 256
FP16_BYTES = 2
KV_BYTES_PER_TOKEN = FULL_ATTENTION_LAYERS * KV_HEADS * HEAD_DIM * 2 * FP16_BYTES
GIB = 1024**3
CONTEXTS = {
    "16K": 16_384,
    "32K": 32_768,
    "128K": 131_072,
    "256K": 262_144,
    "512K": 524_288,
    "1,048,576 (1M positional)": 1_048_576,
}
ACCELERATORS_GB = {
    "NVIDIA L40S · 48 GB": 48,
    "NVIDIA A100 · 80 GB": 80,
    "NVIDIA RTX PRO 6000 Blackwell · 96 GB": 96,
}

CUSTOM_CSS = """
.gradio-container { max-width: 1120px !important; margin: 0 auto !important; }
.openlens-hero { padding: 30px 34px; border: 1px solid var(--border-color-primary); border-radius: 22px; background: linear-gradient(135deg, #142c2b, #17213a 72%, #242039); color: #f4f7fb; }
.openlens-hero h1 { margin: 0 0 10px; color: #f4f7fb !important; font-size: clamp(2rem, 5vw, 3rem); letter-spacing: -.045em; }
.openlens-hero p { max-width: 780px; margin: 0; color: #d3deea !important; font-size: 1.08rem; line-height: 1.65; }
.openlens-kicker { color: #91e1cd !important; text-transform: uppercase; letter-spacing: .14em; font-size: .76rem !important; font-weight: 700; margin-bottom: 12px !important; }
.openlens-note { padding: 14px 16px; border-radius: 12px; border: 1px solid var(--border-color-primary); background: var(--background-fill-secondary); }
footer { display: none !important; }
"""

WORKSPACE_FRAME = f"""
<iframe title="OpenLens live workspace" src="{WORKSPACE_URL}"
  loading="lazy" referrerpolicy="strict-origin-when-cross-origin"
  sandbox="allow-scripts allow-forms allow-same-origin allow-popups allow-downloads"
  style="display:block;width:100%;height:720px;border:1px solid #343b45;border-radius:18px;background:#17191d"
  allow="clipboard-read; clipboard-write">
</iframe>
"""

GUARDRAIL_ROWS = [
    ["ZeroGPU startup", "Disabled compatibility callback; no model load or automatic GPU request", "Startup wiring only"],
    ["GPU idle policy", "Request provider sleep after 20 idle minutes (15–30 min target)", "Grant request; not configured"],
    ["Generation capacity", "One global generation slot; release it between model turns", "Target for grant runtime"],
    ["VM and tool waits", "For waits up to 60 seconds, yield the generation slot and reacquire per turn", "Architecture target; not live here"],
    ["Prefix reuse", "Reuse eligible KV-cache prefixes when supported by the selected runtime", "Planned; not measured"],
    ["Per-user limits", "10 requests/minute per IP and session; 1,024 output tokens", "Prototype policy; grant endpoint pending"],
    ["Request bounds", "32 KiB body; 24,000 user-text characters; one active generation globally", "Prototype policy; grant endpoint pending"],
    ["Abuse guardrails", "Low-friction for legitimate developer work; block clear severe abuse", "Lightweight baseline; not a complete safety system"],
]


def kv_gib(context_tokens: int) -> float:
    return context_tokens * KV_BYTES_PER_TOKEN / GIB


def build_context_rows() -> list[list[str]]:
    return [[label, f"{kv_gib(tokens):.3f} GiB", "Not measured"] for label, tokens in CONTEXTS.items()]


@spaces.GPU(duration=1)
def _zerogpu_startup_placeholder() -> str:
    return "This compatibility callback does not load or run a model."


def explore_feasibility(accelerator: str, context_label: str) -> tuple[str, list[list[str]]]:
    vram_gb = ACCELERATORS_GB[accelerator]
    context_tokens = CONTEXTS[context_label]
    estimate_gib = kv_gib(context_tokens)
    vram_gib = vram_gb * 1_000_000_000 / GIB
    vram_share = estimate_gib / vram_gib * 100
    source_gb = SOURCE_SIZE_BYTES / 1_000_000_000
    source_gap_gb = source_gb - vram_gb
    summary = (
        f"### {accelerator} · {context_label}\n"
        f"- **Published source checkpoint:** {source_gb:.2f} GB across {SOURCE_SHARDS} shards.\n"
        f"- **Raw source-size difference vs. device VRAM:** {source_gap_gb:.2f} GB larger than the listed {vram_gb} GB.\n"
        f"- **Illustrative FP16 full-attention KV cache:** {estimate_gib:.3f} GiB ({vram_share:.2f}% of nominal VRAM).\n\n"
        "This is a formula-based cache estimate from the published configuration, not a measured allocation or fit result. "
        "It excludes model weights/runtime quantization, linear-attention recurrent state, vision state, temporary workspaces, "
        "allocator overhead, and any runtime-specific sliding-window/cache behavior. Raw checkpoint bytes are not a prediction "
        "of quantized/offloaded runtime memory. Grant-hardware validation is still required."
    )
    return summary, build_context_rows()


with gr.Blocks(title="OpenLens · Open Developer Workspace", theme=gr.themes.Soft(), css=CUSTOM_CSS) as demo:
    gr.HTML(
        "<section class='openlens-hero'>"
        "<p class='openlens-kicker'>Open source · Developer-first · Grant-ready</p>"
        "<h1>OpenLens</h1>"
        "<p>An MIT-licensed, free and ad-free agentic developer workspace: a Notion-style knowledge space, "
        "sandboxed cloud VM, web-grounded research, and modular mini-tools—built around one flagship open-weight model at a time.</p>"
        "</section>"
    )

    with gr.Tabs():
        with gr.Tab("Overview & Mission"):
            gr.Markdown(
                "## A practical workspace for building\n"
                "OpenLens brings project notes, research, coding help, and bounded cloud-computer tasks into one calm workspace. "
                "It is open source under the MIT license and designed to be free and ad-free.\n\n"
                "### One flagship model strategy\n"
                "We focus on one open-weight flagship at a time: starting with the official Apache-2.0 "
                f"[Qwen/Qwen4-35B-A3B]({MODEL_URL}), then upgrading as the open-source frontier moves.\n\n"
                "**Honest status:** this Space does not run Qwen4 inference. The embedded workspace serves its existing selected production route; "
                "any reply or live tok/s/TTFT shown there belongs to that route, not to the grant-target checkpoint. No model weights are "
                "downloaded by this showcase. The Qwen4 runtime and grant-hardware benchmarks are pending."
            )
            gr.HTML(WORKSPACE_FRAME)
            gr.Markdown(
                "<div class='openlens-note'>"
                "**Low-friction with baseline guardrails.** The goal is useful, direct help for legitimate coding, debugging, systems, "
                "security research, and creative work, while blocking clear-cut severe abuse. This is a lightweight baseline, not a claim "
                "of comprehensive safety coverage."
                "</div>"
            )

        with gr.Tab("Feasibility & Context Explorer"):
            gr.Markdown(
                "## Inspect the published architecture and transparent estimates\n"
                f"The source repository lists **{SOURCE_SIZE_BYTES / 1_000_000_000:.2f} GB** across **{SOURCE_SHARDS}** safetensors shards. "
                f"The KV estimate uses {FULL_ATTENTION_LAYERS} full-attention layers, {KV_HEADS} KV heads, head dimension {HEAD_DIM}, "
                "K and V tensors, and an illustrative FP16 cache. Select a device and context below.\n\n"
                f"Sources: [official model repository]({MODEL_URL}), [published config]({CONFIG_URL}), and the local "
                "[MODEL-FEASIBILITY.md](https://github.com/gsor56/openlens/blob/main/del/hf-space/MODEL-FEASIBILITY.md) / "
                "[GPU-COMPARISON.md](https://github.com/gsor56/openlens/blob/main/del/hf-space/GPU-COMPARISON.md)."
            )
            with gr.Row():
                accelerator = gr.Dropdown(list(ACCELERATORS_GB), value=list(ACCELERATORS_GB)[0], label="Accelerator profile")
                context = gr.Dropdown(list(CONTEXTS), value="32K", label="Context length")
            estimate = gr.Markdown()
            gr.Markdown("### Context scale\nKV figures below are calculated estimates; every runtime benchmark remains pending.")
            context_table = gr.Dataframe(
                value=build_context_rows(),
                headers=["Context", "Illustrative FP16 full-attention KV cache", "Runtime benchmark"],
                datatype=["str", "str", "str"],
                interactive=False,
                label="Architecture-derived estimate",
            )
            accelerator.change(explore_feasibility, [accelerator, context], [estimate, context_table])
            context.change(explore_feasibility, [accelerator, context], [estimate, context_table])
            gr.Markdown(
                "**Limits:** estimates are not observed VRAM use, throughput, or proof that any context fits. They omit model weights, "
                "linear-attention state, multimodal state, temporary buffers, host RAM, runtime overhead, and quantization/offload details."
            )

        with gr.Tab("Architecture, Traffic & Guardrails"):
            gr.Markdown(
                "## Cost-aware serving design\n"
                "The public showcase currently embeds the live OpenLens workspace; the dedicated Qwen4 serving path is not enabled. "
                "The following controls describe the grant-runtime target and prototype limits, not controls already active on this Space."
            )
            gr.Dataframe(
                value=GUARDRAIL_ROWS,
                headers=["Control", "Target", "Status"],
                datatype=["str", "str", "str"],
                interactive=False,
                label="Grant-runtime policy",
            )
            gr.Markdown(
                "### Request flow\n"
                "A bounded request enters one generation slot. When an agent turn yields to a named VM/tool action, the design releases "
                "the generation slot during waits of up to 60 seconds, then reacquires it for the next model turn. Eligible shared prompt "
                "prefixes may use runtime KV-cache prefix reuse; cache support, isolation, and hit rates must be validated before claiming "
                "a serving benefit. Provider-side GPU sleep after 20 idle minutes is requested separately; an app timer alone cannot "
                "prove billing has stopped."
            )

        with gr.Tab("Benchmarks & Roadmap"):
            gr.Markdown(
                "## What is verified\n"
                f"- Official model identity, Apache-2.0 license metadata, {SOURCE_SHARDS} shard count, and {SOURCE_SIZE_BYTES:,} source bytes.\n"
                "- Published architecture fields used by the transparent KV-cache formula above.\n"
                "- Existing OpenLens chat and its route-specific telemetry are accessible in the Overview tab.\n\n"
                "## What remains pending\n"
                "- Grant hardware allocation and provider-confirmed sleep/wake billing behavior.\n"
                "- Official-checkpoint runtime, quantization/offload feasibility, and repeatable context tests.\n"
                "- Qwen4 tok/s, TTFT, total latency, peak VRAM/RAM, context scaling, cancellation, and quality results.\n\n"
                "Once hardware is provisioned, OpenLens will publish reproducible cold/warm results with exact model revision, runtime, "
                "cache format, context, token counts, and measurement method. Until then, Qwen4 inference benchmarks are **not measured**."
            )
            gr.Markdown(
                "[OpenLens website](https://openlens.cv) · [Source repository](https://github.com/gsor56/openlens) · "
                "[Model card](https://huggingface.co/Qwen/Qwen4-35B-A3B)"
            )

    with gr.Column(visible=False):
        zerogpu_placeholder = gr.Button("Disabled ZeroGPU compatibility callback", interactive=False)
        zerogpu_placeholder.click(_zerogpu_startup_placeholder)

    demo.load(explore_feasibility, [accelerator, context], [estimate, context_table])

if __name__ == "__main__":
    demo.launch()
