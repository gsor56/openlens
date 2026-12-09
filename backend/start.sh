#!/usr/bin/env bash
# OpenLens: container-safe supervised services, no systemd.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
export PATH="$ROOT/runtime/bin:$ROOT/.venv/bin:$PATH"
export PLAYWRIGHT_BROWSERS_PATH="$ROOT/runtime/browsers"
export LD_LIBRARY_PATH="$ROOT/runtime/sysroot/usr/lib/x86_64-linux-gnu:$ROOT/runtime/sysroot/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
export LLAMA_URL="${LLAMA_URL:-http://127.0.0.1:8080}"
export OMP_NUM_THREADS=1
export OPENBLAS_NUM_THREADS=1
# Only our local cloudflared reaches loopback: accepting its visitor header is
# safe here and avoids treating every public visitor as the same localhost IP.
export TRUST_CLOUDFLARE_HEADERS=1
if [[ -f runtime/browser-ready ]]; then export BROWSER_AVAILABLE=1; else export BROWSER_AVAILABLE=0; fi
mkdir -p runtime/logs
[[ -f runtime/install-complete ]] || { echo 'Run bash backend/install.sh first'; exit 1; }
[[ -f backend/server.py ]] || { echo 'backend/server.py is missing'; exit 1; }
DEFAULT_MODEL_URL='https://huggingface.co/mradermacher/Qwen2.5-3B-Instruct-abliterated-GGUF/resolve/main/Qwen2.5-3B-Instruct-abliterated.Q4_K_M.gguf'
if [[ "${MODEL_URL:-$DEFAULT_MODEL_URL}" == "$DEFAULT_MODEL_URL" ]]; then
  EXPECTED_MODEL_SHA="${MODEL_SHA256:-c771d34ef5ad81f3a2ffb44a747c61de35b7ea2cc1fa522d9613e872a6dfe9eb}"
  echo "[OpenLens] verifying model SHA256 before launch"
  printf '%s  %s\n' "$EXPECTED_MODEL_SHA" models/model.gguf | sha256sum --check -
fi
if [[ -n "${OPENLENS_API_SECRET:-}" && -z "${API_SECRET:-}" ]]; then export API_SECRET="$OPENLENS_API_SECRET"; fi
PIDS=()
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
# One inference slot maximizes the per-request context and leaves browser memory.
# Never exceed 2 slots or remove --no-mmap under the 4 GB memory ceiling.
watch llama .venv/bin/python backend/cpu_limit.py --percent "${MODEL_CPU_PERCENT:-85}" -- llama.cpp/build/bin/llama-server -m models/model.gguf \
  --host 127.0.0.1 --port 8080 -t 1 -tb 1 -c 4096 --parallel 1 -b 16 -ub 16 \
  --cache-type-k q8_0 --cache-type-v q8_0 --cache-prompt -fa on --load-mode none & PIDS+=("$!")
watch api .venv/bin/python -m uvicorn backend.server:app --host 127.0.0.1 --port 8000 --workers 1 --no-access-log --no-proxy-headers & PIDS+=("$!")
watch status .venv/bin/python backend/status.py & PIDS+=("$!")
TOKEN="${CLOUDFLARE_TUNNEL_TOKEN:-${CLOUDFLARED_TOKEN:-}}"
if [[ -n "$TOKEN" ]]; then
  # Keep credentials out of argv and supervisor logs.
  export TUNNEL_TOKEN="$TOKEN"
  watch tunnel cloudflared tunnel --no-autoupdate --protocol http2 run & PIDS+=("$!")
else
  watch tunnel cloudflared tunnel --no-autoupdate --protocol http2 --url http://127.0.0.1:8000 & PIDS+=("$!")
fi
wait
