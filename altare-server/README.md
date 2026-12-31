# Altare application backup

Read-only export of the live OpenLens application through the existing Altare Files API. See `BACKUP_MANIFEST.json` for the capture time, exact file inventory, exclusions, and live read-back SHA-256 checks.

The original server layout is preserved: `boot.sh`, `backend/` (including requirements and startup scripts), and `kaggle_gpu/`. The repository's main `backend/` remains the development source; this directory records the deployed version separately. Operational tooling is in `scripts/altare_ops.py`.

No `.env`, runtime secret directory, administrative credentials, model weights, virtual environment, dependency directory, crash dump, logs, or application data are included. `.env.example` lists variable names with blank values. Supply private values through the deployment environment; never commit them.

This is an application-code backup, not a backup of live user data or model artifacts. No server restart, upload, configuration change, or inference request was performed while collecting it.
