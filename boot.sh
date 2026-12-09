#!/usr/bin/env bash
# OpenLens Altare container entrypoint. Run from a clone, or upload beside backend/.
set -Eeuo pipefail
cd "$(dirname "${BASH_SOURCE[0]}")"
mkdir -p runtime/logs
exec > >(tee -a runtime/logs/bootstrap.log) 2>&1
echo "[OpenLens] bootstrap $(date -u +%FT%TZ) uid=$(id -u)"
if [[ -f runtime/install-complete ]]; then
  bash backend/install.sh --models-only
else
  bash backend/install.sh
fi
exec bash backend/start.sh
