"""Minimal Altare discovery/deploy helper. Stdlib only; no credential output.

python scripts/altare_ops.py --env /private/control/.env inspect
python scripts/altare_ops.py --env /private/control/.env upload
python scripts/altare_ops.py --env /private/control/.env logs --name install

This never sends power signals or modifies startup settings. Upload only sends
the explicit backend/bootstrap allowlist, never the local control .env.
"""
import argparse
import json
from pathlib import Path
import re
import urllib.error
import urllib.parse
import urllib.request


def config(path):
    values = {}
    for line in Path(path).read_text(encoding="utf-8-sig").splitlines():
        m = re.match(r"\s*(?:export\s+)?([A-Za-z_][A-Za-z0-9_]*)\s*=\s*(.*)", line)
        if m:
            values[m[1]] = m[2].strip().strip("\"'")
    return values


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--env", required=True, help="Private control-plane .env, never uploaded")
    parser.add_argument("action", choices=["inspect", "upload", "logs", "status"])
    parser.add_argument("--name", default="install", choices=["install", "bootstrap", "llama", "api", "tunnel"])
    args = parser.parse_args()
    env = config(args.env)
    base = env.get("ALTARE_API_BASE_URL", "https://console.altare.gg/api").rstrip("/")

    def api(path, data=None):
        payload = json.dumps(data).encode() if data is not None else None
        req = urllib.request.Request(base + path, data=payload, headers={
            "Authorization": "Bearer " + env["ALTARE_API_KEY"],
            "Accept": "application/json", "Content-Type": "application/json", "User-Agent": "Mozilla/5.0 OpenLens-ops/1.0",
        })
        try:
            with urllib.request.urlopen(req, timeout=45) as response:
                return json.load(response)
        except urllib.error.HTTPError as error:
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
    elif args.action == "upload":
        root = Path(__file__).resolve().parents[1]
        files = ["boot.sh", "backend/install.sh", "backend/start.sh", "backend/server.py", "backend/research.py", "backend/inference.py", "backend/model_catalog.py", "backend/model_runtime.py", "backend/status.py", "backend/cpu_limit.py", "backend/requirements.txt", "backend/__init__.py"]
        for name in files:
            api(prefix + "/files/write", {"path": "/" + name, "content": (root / name).read_text(encoding="utf-8").replace("\r\n", "\n")})
            print("Uploaded " + name)
        print("No power/startup changes sent. Restart only after reviewing current work.")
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
