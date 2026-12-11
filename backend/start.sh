#!/usr/bin/env bash
# OpenLens: container-safe supervised services, no systemd.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PATH="$ROOT/runtime/bin:$ROOT/.venv/bin:$PATH"
export PLAYWRIGHT_BROWSERS_PATH="$ROOT/runtime/browsers"
export LD_LIBRARY_PATH="$ROOT/runtime/sysroot/usr/lib/x86_64-linux-gnu:$ROOT/runtime/sysroot/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
export LLAMA_URL=http://127.0.0.1:8080
export OPENLENS_MANAGED_MODELS=1
export MODEL_CPU_PERCENT="${MODEL_CPU_PERCENT:-105}"
export MODEL_THREADS="${MODEL_THREADS:-1}"
export MODEL_BATCH_THREADS="${MODEL_BATCH_THREADS:-2}"
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
# Only our local cloudflared reaches loopback: accepting its visitor header is
# safe here and avoids treating every public visitor as the same localhost IP.
export TRUST_CLOUDFLARE_HEADERS=1
if [[ -f runtime/browser-ready ]]; then export BROWSER_AVAILABLE=1; else export BROWSER_AVAILABLE=0; fi
mkdir -p runtime/logs
[[ -f runtime/install-complete ]] || { echo 'Run bash backend/install.sh first'; exit 1; }
[[ -f backend/server.py ]] || { echo 'backend/server.py is missing'; exit 1; }
if command -v lscpu >/dev/null; then
  LC_ALL=C lscpu | awk '/^(Architecture|Model name|Flags):/' >runtime/logs/cpu.log || true
fi
if ! .venv/bin/python -c 'import websockets' >/dev/null 2>&1; then
  uv pip install --python .venv/bin/python 'websockets>=15,<17' >>runtime/logs/install.log 2>&1
fi
if [[ -n "${OPENLENS_API_SECRET:-}" && -z "${API_SECRET:-}" ]]; then export API_SECRET="$OPENLENS_API_SECRET"; fi
if [[ -n "${KAGGLE_API_TOKEN:-}" ]] && ! command -v kaggle >/dev/null; then
  echo '[OpenLens] Kaggle CLI missing; Fast CPU can serve, but GPU wake requires router setup.'
fi
PIDS=()
if [[ -z "${CLOUDFLARE_TUNNEL_TOKEN:-${CLOUDFLARED_TOKEN:-}}" ]]; then export OPENLENS_QUICK_TUNNEL=1; fi
shutdown() {
  trap - TERM INT EXIT
  for child in "${PIDS[@]}"; do kill -TERM "$child" 2>/dev/null || true; done
  wait || true
}
trap shutdown TERM INT EXIT
watch() {
  local label="$1"; shift
  trap '[[ -n "${child:-}" ]] && kill -TERM "$child" 2>/dev/null; exit 0' TERM INT
  while true; do
    echo "[OpenLens] starting $label $(date -u +%FT%TZ)"
    "$@" >>"runtime/logs/$label.log" 2>&1 & child=$!
    wait "$child" || true
    echo "[OpenLens] $label exited; restarting in 3 seconds"
    sleep 3
  done
}
watch api .venv/bin/python -m uvicorn backend.server:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log --no-proxy-headers --ws websockets-sansio --ws-max-size 4096 --ws-max-queue 4 --ws-per-message-deflate false --timeout-graceful-shutdown 5 & PIDS+=("$!")
watch status .venv/bin/python backend/status.py & PIDS+=("$!")
TOKEN="${CLOUDFLARE_TUNNEL_TOKEN:-${CLOUDFLARED_TOKEN:-}}"
if [[ -n "$TOKEN" ]]; then
  # Keep credentials out of argv and supervisor logs.
  export TUNNEL_TOKEN="$TOKEN"
  watch tunnel cloudflared tunnel --no-autoupdate --protocol http2 run & PIDS+=("$!")
else
  watch tunnel cloudflared tunnel --no-autoupdate --protocol http2 --metrics 127.0.0.1:49312 --url http://127.0.0.1:8000 & PIDS+=("$!")
fi
wait
