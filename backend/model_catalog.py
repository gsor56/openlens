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


CATALOG = {model.key: model for model in (
    ModelSpec("fast", "Huihui-Qwen3-1.7B-abliterated-v2", "Fast · Qwen3 1.7B", "Q5_K_M",
              "Huihui-Qwen3-1.7B-abliterated-v2-GGUF", "af887f397e0b7592d2c121223bbaeafa0fd200e1",
              "Huihui-Qwen3-1.7B-abliterated-v2.Q5_K_M.gguf", 1257876064,
              "7fcf4972d2553dd2f9dcae201419fb078b33f17b3f62226688fae1a95b8f05fe"),
    ModelSpec("smart", "Huihui-Qwen3-4B-Thinking-2507-abliterated", "Deep · Qwen3 4B Thinking", "Q4_K_M",
              "Huihui-Qwen3-4B-Thinking-2507-abliterated-i1-GGUF", "e1e518c47305e92a3d52f25a92835b2322c13f81",
              "Huihui-Qwen3-4B-Thinking-2507-abliterated.i1-Q4_K_M.gguf", 2497281632,
              "ec3ab8a45bb9c13fcde0bd914becc03019330f2b03bfb493de1e7a3db14bba21", True),
)}
DEFAULT_MODEL = CATALOG["fast"]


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
        raise SystemExit("Insufficient disk for both GGUFs and the install reserve; existing models were not removed.")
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
