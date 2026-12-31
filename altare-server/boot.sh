#!/usr/bin/env bash
# OpenLens Altare container entrypoint. Run from a clone, or upload beside backend/.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p runtime/logs
if [[ $(id -u) -eq 0 ]]; then chown -R 1000:1000 runtime/logs 2>/dev/null || true; fi
LOG_DIR=runtime/logs
if ! touch "$LOG_DIR/.write-check" 2>/dev/null; then
  LOG_DIR="runtime/logs-$(id -u)"
  mkdir -p "$LOG_DIR"
fi
rm -f "$LOG_DIR/.write-check" 2>/dev/null || true
exec > >(tee -a "$LOG_DIR/bootstrap.log") 2>&1
echo "[OpenLens] bootstrap $(date -u +%FT%TZ) uid=$(id -u)"
if [[ -f runtime/install-complete ]]; then
  bash backend/install.sh --models-only
else
  bash backend/install.sh
fi
exec bash backend/start.sh
