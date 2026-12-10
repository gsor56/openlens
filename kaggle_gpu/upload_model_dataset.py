"""Run inside Kaggle, then publish /kaggle/working/model as a private Dataset."""

import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys

REPO = "mradermacher/Qwen3-30B-A3B-abliterated-GGUF"
REVISION = "5eed9fdfc8dd2a614fa0f344befbb68d9e049978"
GGUF = "Qwen3-30B-A3B-abliterated.Q4_K_M.gguf"
SIZE = 18_556_686_304
SHA256 = "60549f0232ed856dd0268e006e8f764620ea3eeaac3239ff0843e647dd9ae128"


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", default=os.environ.get("KAGGLE_USERNAME"))
    args = parser.parse_args()
    if not args.owner or not re.fullmatch(r"[a-zA-Z0-9_-]{2,64}", args.owner):
        parser.error("Provide your Kaggle account slug with --owner.")
    working = Path("/kaggle/working")
    if not working.is_dir() or sys.platform != "linux":
        parser.error("Run on Kaggle, not from your workstation.")
    output = working / "model"
    output.mkdir(exist_ok=True)
    target = output / GGUF
    if not target.is_file() or target.stat().st_size != SIZE:
        if shutil.disk_usage(output).free < SIZE + 100_000_000:
            raise SystemExit("Not enough Kaggle working disk for the GGUF.")
        deps = working / ".openlens-hub"
        subprocess.run([sys.executable, "-m", "pip", "install", "--quiet", "--target", str(deps),
                        "huggingface_hub[hf_transfer]==0.30.2"], check=True)
        sys.path.insert(0, str(deps))
        os.environ.update(HF_HUB_ENABLE_HF_TRANSFER="1", HF_HUB_DISABLE_XET="1", HF_HUB_DISABLE_IMPLICIT_TOKEN="1")
        from huggingface_hub import hf_hub_download

        downloaded = hf_hub_download(REPO, GGUF, revision=REVISION, local_dir=working / ".openlens-download")
        Path(downloaded).replace(target)
    with target.open("rb") as weights:
        if target.stat().st_size != SIZE or hashlib.file_digest(weights, "sha256").hexdigest() != SHA256:
            raise SystemExit("Downloaded GGUF did not match the pinned size and SHA-256.")
    (output / "dataset-metadata.json").write_text(json.dumps({
        "id": f"{args.owner}/qwen3-30b-a3b-gguf", "title": "Qwen3 30B A3B GGUF (OpenLens)",
        "licenses": [{"name": "apache-2.0"}],
        "description": f"Q4_K_M from {REPO}, revision {REVISION}. SHA-256: {SHA256}.",
    }, indent=2) + "\n", encoding="utf-8")
    print(f"Verified {target}. Publish only {output} and keep its visibility private.")


if __name__ == "__main__":
    main()
