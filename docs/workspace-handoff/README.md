# OpenLens local control workspace

This directory contains the original build briefs and private `.env`. Never publish `.env` or copy tokens into documentation, terminal logs, screenshots, or remote commands.

- Repository: https://github.com/gsor56/openlens
- Public site: https://gsor56.github.io/openlens/ (initial version verified; check WORK_LOG for latest revision)
- Altare console: https://console.altare.gg
- Altare API: https://console.altare.gg/api
- Temporary source/build workspace: `C:\Users\DELL\AppData\Local\Temp\openlens-build`
- Temporary QA Python environment: `C:\Users\DELL\AppData\Local\Temp\openlens-tools`
- Local progress and handoff: `WORK_LOG.md`

The GitHub repository is the source of truth for application code. Local prompts are design briefs, not proof of completed work. Local scratch remains until remote code is pushed and deployment verified. No model weights or databases belong on this workstation.

## Confirmed discovery, 2026-12-08

GitHub identity and repository verified. Altare bearer token successfully read team identity, listed the OpenLens server, fetched details, and listed its root directory. Correct team/server UUIDs are stored privately in `.env`. The previous panel URL and numeric server ID were incorrect for this API.

Actual server limits: 4096 MB RAM, 125% CPU, 15360 MB disk, Singapore. The template is Node.js with a shell-capable Linux container, not an Altare native Git-deployed app. Native Git deploy APIs cannot be assumed to work on it.

## Credential contract

`GITHUB_TOKEN`, `GITHUB_USERNAME`, `ALTARE_PANEL_URL`, `ALTARE_API_BASE_URL`, `ALTARE_API_KEY`, `ALTARE_TENANT_ID`, `ALTARE_SERVER_ID`, `ALTARE_PTERO_IDENTIFIER`. Optional: `ALTARE_EMAIL`, `ALTARE_PASSWORD`, `CLOUDFLARE_TUNNEL_TOKEN`, `OPENLENS_API_SECRET`. Do not print values. Use API access rather than panel passwords where available.

## Continue safely

Read this file, `WORK_LOG.md`, GitHub `README.md`, and GitHub `AGENTS.md` before resuming. Check live APIs and current logs rather than assuming yesterday's state. Never label mock screenshots as live inference. Never present estimated throughput, memory, or uptime as measurements.

