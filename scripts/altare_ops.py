"""Minimal Altare discovery/deploy helper. Stdlib only; no credential output.

python scripts/altare_ops.py --env /private/control/.env inspect
python scripts/altare_ops.py --env /private/control/.env upload
python scripts/altare_ops.py --env /private/control/.env verify
python scripts/altare_ops.py --env /private/control/.env logs --name install

This never sends power signals or modifies startup settings. Upload only sends
the explicit backend/bootstrap allowlist, never the local control .env.
"""
import argparse
import hmac
import json
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request


RUNTIME_FILES = (
    "boot.sh", "backend/install.sh", "backend/start.sh", "backend/__init__.py",
    "backend/research.py", "backend/inference.py", "backend/model_catalog.py", "backend/model_runtime.py",
    "backend/status.py", "backend/cpu_limit.py", "backend/requirements.txt",
    "backend/tools/python_sandbox.py", "kaggle_gpu/kernel.py", "kaggle_gpu/kernel-metadata.json",
    "kaggle_gpu/models.json", "backend/gpu_catalog.py", "backend/gpu.py", "backend/gpu_wake.py", "backend/presence.py",
    "backend/server.py", "backend/nvidia.py", "backend/nvidia_models.json", "backend/images.py",
    "backend/gpu_fsm.py", "backend/telemetry.py",
)


def config(path):
    values = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)", line)
        if m:
            values[m[1]] = m[2].strip().strip("\"'")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, help="Private control-plane .env; the file itself is never uploaded")
    parser.add_argument("action", choices=["inspect", "upload", "verify", "logs", "status", "provision-nvidia", "provision-gpu", "provision-wake"])
    parser.add_argument("--name", default="install", choices=["install", "bootstrap", "llama", "api", "tunnel"])
    args = parser.parse_args()
    env = config(args.env)
    base = env.get("ALTARE_API_BASE_URL", "https://console.altare.gg/api").rstrip("/")

    def api(path, data=None, *, missing_ok=False):
        payload = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(base + path, data=payload, headers={
            "Authorization": "Bearer " + env["ALTARE_API_KEY"],
            "Accept": "application/json", "Content-Type": "application/json", "User-Agent": "Mozilla/5.0 OpenLens-ops/1.0",
        })
        try:
            with urllib.request.urlopen(req, timeout=45) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
            if missing_ok and error.code == 404:
                return None
            raise SystemExit(f"Altare returned HTTP {error.code}; credentials and response body withheld.")

    identity = api("/api-tokens/self")
    team = identity["team"]["id"]
    servers = api(f"/tenants/{team}/servers")["items"]
    server_id = env.get("ALTARE_SERVER_ID")
    matches = [s for s in servers if s["id"] == server_id] if server_id else [s for s in servers if s["name"] == "OpenLens"]
    if len(matches) != 1:
        raise SystemExit("Expected exactly one matching server. Inspect configuration privately.")
    server = matches[0]
    prefix = f"/tenants/{team}/servers/{server['id']}"

    if args.action == "inspect":
        details = api(prefix + "/details")
        print(json.dumps({"name": server["name"], "memoryMb": server.get("memoryMb"), "diskMb": server.get("diskMb"), "cpuPercent": server.get("cpuPercent"), "location": details.get("location"), "git_connected": details.get("git") is not None}, indent=2))
    elif args.action in {"upload", "verify"}:
        root = Path(__file__).resolve().parents[1]
        wanted = {name: (root / name).read_text(encoding="utf-8") for name in RUNTIME_FILES}
        if args.action == "upload":
            for parent, directory in (("/backend", "tools"), ("/", "kaggle_gpu")):
                path = parent.rstrip("/") + "/" + directory
                if api(prefix + "/files?" + urllib.parse.urlencode({"path": path}), missing_ok=True) is None:
                    api(prefix + "/files/directories", {"path": parent, "name": directory})
            for name, content in wanted.items():
                api(prefix + "/files/write", {"path": "/" + name, "content": content})
                print("Uploaded " + name, flush=True)
            print("No power/startup changes sent. Verify files before restarting.")
        else:
            for name, content in wanted.items():
                result = api(prefix + "/files/contents?" + urllib.parse.urlencode({"path": "/" + name}))
                if result.get("content") != content:
                    raise SystemExit(f"Read-back mismatch: {name}")
            print(f"Verified {len(wanted)} remote runtime files.")
    elif args.action in {"provision-nvidia", "provision-gpu", "provision-wake"}:
        gpu_key = args.action == "provision-gpu"
        wake = args.action == "provision-wake"
        variable = "KAGGLE_API_TOKEN" if wake else "GPU_SHARED_SECRET" if gpu_key else "NVIDIA_API_KEY"
        key = next((value for name, value in env.items() if name.casefold() == variable.casefold()), "")
        if not re.fullmatch(r"[!-~]{16,2048}" if wake else r"[A-Za-z0-9_-]{32,128}" if gpu_key else r"nvapi-[A-Za-z0-9_-]{16,500}", key):
            raise SystemExit(f"The private .env has no valid {variable}.")
        if wake:
            owner = env.get("KAGGLE_USERNAME", "")
            if not re.fullmatch(r"[a-zA-Z0-9_-]{2,64}", owner):
                raise SystemExit("Set the Kaggle owner before provisioning unattended wake.")
            settings = {"KAGGLE_API_TOKEN": key, "KAGGLE_KERNEL_SLUG": f"{owner}/openlens-gpu",
                        "KAGGLE_QWEN3_DATASET": f"{owner}/qwen3-30b-a3b-gguf", "KAGGLE_QWEN4_DATASET": f"{owner}/qwen4-35b-a3b-gguf",
                        "KAGGLE_AUTO_WAKE": env.get("KAGGLE_AUTO_WAKE", "1")}
            key = json.dumps(settings, sort_keys=True)
        path = "/runtime/secrets"
        entries = api(prefix + "/files?" + urllib.parse.urlencode({"path": "/runtime"}))["items"]
        existing = next((entry for entry in entries if entry["name"] == "secrets"), None)
        if existing is None:
            api(prefix + "/files/directories", {"path": "/runtime", "name": "secrets"})
        elif existing.get("isFile") or existing.get("isSymlink"):
            raise SystemExit("Expected /runtime/secrets to be a real directory.")
        filename = ".kaggle-wake.json" if wake else ".gpu-shared-secret" if gpu_key else ".nvidia-api-key"
        secret_path = path + "/" + filename
        if gpu_key or wake:
            entries = api(prefix + "/files?" + urllib.parse.urlencode({"path": path}))["items"]
            prior = next((entry for entry in entries if entry["name"] == filename), None)
            if prior:
                if not prior.get("isFile") or prior.get("isSymlink"):
                    raise SystemExit("Expected the worker pairing key to be a regular file.")
                contents = api(prefix + "/files/contents?" + urllib.parse.urlencode({"path": secret_path}))
                if not hmac.compare_digest(contents.get("content", ""), key):
                    raise SystemExit("A different worker pairing key is already present; not rotating it.")
                print(f"Verified existing {variable} on Altare without rotation.")
                return
        api(prefix + "/files/write", {"path": secret_path, "content": key})
        result = api(prefix + "/files/contents?" + urllib.parse.urlencode({"path": secret_path}))
        if not hmac.compare_digest(result.get("content", ""), key):
            raise SystemExit(f"{variable} did not match during read-back; its value was withheld.")
        print(f"Verified {variable} on Altare. Restart separately to enable it.")
    elif args.action == "status":
        result = api(prefix + "/files/contents?path=" + urllib.parse.quote("/runtime/status.json", safe=""))
        print(result["content"])
    else:
        result = api(prefix + "/files/contents?path=" + urllib.parse.quote(f"/runtime/logs/{args.name}.log", safe=""))
        text = "\n".join(result["content"].splitlines()[-30:])
        # Defensive redaction if an upstream executable ever prints a secret.
        for key, value in env.items():
            if value and any(word in key for word in ("TOKEN", "KEY", "PASS", "SECRET", "EMAIL")):
                text = text.replace(value, "[REDACTED]")
        print(text)


if __name__ == "__main__":
    main()
