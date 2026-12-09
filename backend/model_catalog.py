"""Pinned GGUF catalog and resumable, verified provisioning."""
from __future__ import annotations

import hashlib
import os
from dataclasses import dataclass
from pathlib import Path
import shutil
import subprocess


ROOT = Path(__file__).resolve().parents[1]
MODELS_DIR = ROOT / "models"
DISK_RESERVE = 768 * 1024**2


@dataclass(frozen=True)
class ModelSpec:
    key: str
    name: str
    label: str
    quantization: str
    repo: str
    revision: str
    filename: str
    size: int
    sha256: str
    thinking_only: bool = False

    @property
    def path(self) -> Path:
        return MODELS_DIR / self.filename

    @property
    def url(self) -> str:
        return f"https://huggingface.co/mradermacher/{self.repo}/resolve/{self.revision}/{self.filename}"

    def view(self) -> dict:
        return {"id": self.key, "name": self.name, "label": self.label, "quantization": self.quantization,
                "size_bytes": self.size, "installed": installed(self)}


def fast_variant(quantization: str, size: int, sha256: str) -> ModelSpec:
    name = "Huihui-Qwen3-1.7B-abliterated-v2"
    return ModelSpec("fast", name, "Fast · Qwen3 1.7B", quantization, name + "-GGUF",
                     "af887f397e0b7592d2c121223bbaeafa0fd200e1", f"{name}.{quantization}.gguf", size, sha256)


FAST_MODELS = {
    "Q4_K_S": fast_variant("Q4_K_S", 1060186720, "6a8952d8f68719cc657ee499ceff38becd7dfc11a0c012c1081165ead8ac4aeb"),
    "Q5_K_M": fast_variant("Q5_K_M", 1257876064, "7fcf4972d2553dd2f9dcae201419fb078b33f17b3f62226688fae1a95b8f05fe"),
}
FAST_QUANT = os.getenv("FAST_MODEL_QUANTIZATION", "Q4_K_S")
if FAST_QUANT not in FAST_MODELS:
    raise ValueError("FAST_MODEL_QUANTIZATION must be Q4_K_S or Q5_K_M")
DEFAULT_MODEL = FAST_MODELS[FAST_QUANT]
CATALOG = {
    "fast": DEFAULT_MODEL,
    "smart": ModelSpec("smart", "Huihui-Qwen3-4B-Thinking-2507-abliterated", "Deep · Qwen3 4B Thinking", "Q4_K_M",
                       "Huihui-Qwen3-4B-Thinking-2507-abliterated-i1-GGUF", "e1e518c47305e92a3d52f25a92835b2322c13f81",
                       "Huihui-Qwen3-4B-Thinking-2507-abliterated.i1-Q4_K_M.gguf", 2497281632,
                       "ec3ab8a45bb9c13fcde0bd914becc03019330f2b03bfb493de1e7a3db14bba21", True),
}


def receipt(model: ModelSpec) -> str:
    info = model.path.stat()
    return f"{model.sha256} {info.st_size} {info.st_mtime_ns}\n"


def installed(model: ModelSpec) -> bool:
    try:
        return (model.path.is_file() and not model.path.is_symlink() and model.path.stat().st_size == model.size
                and model.path.with_suffix(".verified").read_text(encoding="ascii") == receipt(model))
    except (OSError, UnicodeError):
        return False


def verify(path: Path, model: ModelSpec) -> None:
    if path.is_symlink() or path.stat().st_size != model.size:
        raise ValueError(f"Unexpected size or path for {model.key} GGUF")
    with path.open("rb") as weights:
        if weights.read(4) != b"GGUF":
            raise ValueError(f"Missing GGUF header for {model.key}")
        weights.seek(0)
        digest = hashlib.file_digest(weights, "sha256").hexdigest()
        if hasattr(os, "posix_fadvise"):
            try:
                os.posix_fadvise(weights.fileno(), 0, 0, os.POSIX_FADV_DONTNEED)
            except OSError:
                pass
    if digest != model.sha256:
        raise ValueError(f"SHA-256 mismatch for {model.key} GGUF")


def provision() -> None:
    MODELS_DIR.mkdir(parents=True, exist_ok=True)
    required = 0
    for model in CATALOG.values():
        part = model.path.with_suffix(".gguf.part")
        if installed(model) or (model.path.is_file() and model.path.stat().st_size == model.size):
            continue
        partial_size = part.stat().st_size if part.is_file() else 0
        required += model.size - min(model.size, partial_size)
    if required and shutil.disk_usage(MODELS_DIR).free < required + DISK_RESERVE:
        raise SystemExit("Insufficient disk for the selected Fast and Deep GGUFs and the install reserve; existing models were not removed.")
    for model in CATALOG.values():
        if installed(model):
            continue
        print(f"[OpenLens] provisioning {model.key} GGUF ({model.size} bytes)", flush=True)
        part = model.path.with_suffix(".gguf.part")
        if model.path.is_file() and model.path.stat().st_size == model.size:
            verify(model.path, model)
        else:
            if part.is_symlink() or (part.exists() and part.stat().st_size > model.size):
                raise ValueError(f"Invalid partial download for {model.key}")
            if not part.is_file() or part.stat().st_size != model.size:
                subprocess.run(["curl", "--fail", "--location", "--silent", "--show-error", "--retry", "4",
                                "--connect-timeout", "15", "--speed-limit", "16384", "--speed-time", "45",
                                "--continue-at", "-", model.url, "-o", str(part)], check=True)
            verify(part, model)
            part.replace(model.path)
        marker = model.path.with_suffix(".verified")
        pending = marker.with_suffix(".verified.tmp")
        pending.write_text(receipt(model), encoding="ascii")
        pending.replace(marker)
        print(f"[OpenLens] verified {model.key} GGUF SHA-256", flush=True)


if __name__ == "__main__":
    provision()
