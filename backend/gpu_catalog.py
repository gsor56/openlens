"""Public, pinned identities shared with the private Kaggle worker."""
import json
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "kaggle_gpu"
GPU_MODELS = json.loads((ROOT / "models.json").read_text(encoding="utf-8"))
QWEN4 = "qwen4-35b-a3b"
QWEN3 = "qwen3-30b-a3b"
MODEL_IDS = {spec["name"]: key for key, spec in GPU_MODELS.items()}


def checked_id(value):
    if value not in GPU_MODELS:
        raise ValueError("Unknown Kaggle GPU model: expected qwen4-35b-a3b or qwen3-30b-a3b.")
    return value
