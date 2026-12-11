"""Stage and optionally publish a private model Dataset from inside Kaggle."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile

if __package__:
    from .kernel import MODELS, download_weights, valid_file
else:
    from kernel import MODELS, download_weights, valid_file


def staging_path(spec):
    return Path("/tmp/dataset_stage") if spec["size"] >= 20_000_000_000 else Path("/kaggle/working/model")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--owner", default=os.environ.get("KAGGLE_USERNAME"))
    parser.add_argument("--model", choices=MODELS, default=os.getenv("GPU_MODEL_ID", "qwen3-30b-a3b"))
    parser.add_argument("--publish", action="store_true", help="Create the Dataset privately with the Kaggle CLI.")
    args = parser.parse_args()
    if not args.owner or not re.fullmatch(r"[a-zA-Z0-9_-]{2,64}", args.owner):
        parser.error("Provide your Kaggle account slug with --owner.")
    if not Path("/kaggle/working").is_dir() or sys.platform != "linux":
        parser.error("Run inside Kaggle, not on the router or workstation.")
    spec = MODELS[args.model]
    output = staging_path(spec)
    output.mkdir(mode=0o700, exist_ok=True)
    target = output / spec["filename"]
    metadata = output / "dataset-metadata.json"
    if output.is_symlink() or any(item not in (target, metadata) or item.is_symlink() for item in output.iterdir()):
        parser.error("The staging folder must contain only this model and its metadata.")
    if args.publish and not shutil.which("kaggle"):
        parser.error("The Kaggle CLI is required in the publishing notebook.")
    if not target.exists():
        with tempfile.TemporaryDirectory(prefix="openlens-import-", dir=output.parent) as scratch:
            download_weights(Path(scratch), spec).replace(target)
    else:
        with target.open("rb") as weights:
            if not valid_file(target, spec) or hashlib.file_digest(weights, "sha256").hexdigest() != spec["sha256"]:
                parser.error("The staged file does not match the pinned GGUF.")
    slug = f"{args.owner}/{args.model}-gguf"
    metadata.write_text(json.dumps({"id": slug, "title": args.model.upper() + " GGUF (OpenLens)",
        "licenses": [{"name": "apache-2.0"}], "description": f"{spec['repo']} at {spec['revision']}; SHA-256: {spec['sha256']}."},
        indent=2) + "\n", encoding="utf-8")
    print(f"Verified {target.name} for private Dataset {slug}.", flush=True)
    if args.publish:
        subprocess.run(["kaggle", "datasets", "create", "-p", str(output)], check=True)
        print("Private create submitted. Verify READY, visibility and file size before mounting.")


if __name__ == "__main__":
    main()
