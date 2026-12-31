## ADD-ON DIRECTIVES: ZERO-LOCAL-STORAGE CLOUD DEPLOYMENT & REPO AUTOMATION

1. **Project Identity (`OpenLens`)**
   - Use **`OpenLens`** as the official project, repository, and UI brand name everywhere (`README.md`, `index.html`, page titles, license headers, and server metadata).
   - Configure the primary model in `install.sh` and `server.py` as **`Qwen2.5-3B-Instruct-abliterated`** (`Q4_K_M` GGUF) with `Llama-3.2-3B-Instruct-abliterated` documented as an optional swap.

2. **Zero Local Persistence (GitHub + Altare Server Only)**
   - **Do NOT leave permanent build artifacts, model weights, or databases on the local workstation.** Use only a temporary scratch workspace (e.g., `/tmp/openlens-build` or system temp dir) during execution, and **delete the local scratch directory** once all code is pushed to GitHub and verified live on Altare.
   - Read all deployment secrets from `.env` in the workspace root (never hardcode tokens or commit `.env` to Git):
     - `GITHUB_TOKEN` (full-permission Personal Access Token) & `GITHUB_USERNAME`
     - `ALTARE_PANEL_URL` / `ALTARE_API_KEY` / `ALTARE_SERVER_ID` (and/or `ALTARE_SSH_HOST`, `ALTARE_SSH_USER`, `ALTARE_SSH_PASS`, `ALTARE_SFTP_PORT`)
     - `CLOUDFLARE_TUNNEL_TOKEN` (optional, if present in `.env` for Named Tunnel; otherwise fall back to Quick Tunnel and auto-update `config.json` in the GitHub repo)

3. **Automated GitHub Repository Creation & GitHub Pages Activation**
   - Using `GITHUB_TOKEN` from `.env` via the GitHub REST API (`POST https://api.github.com/user/repos`), create a brand-new public repository named **`openlens`** with `license_template: "mit"`, `auto_init: false`, and full description.
   - Push the complete codebase (including Playwright-captured UI screenshots inside `docs/screenshots/`) directly to `main`.
   - Enable **GitHub Pages** via API (`POST /repos/{owner}/openlens/pages` serving from `main` `/`) and verify the live `https://{GITHUB_USERNAME}.github.io/openlens/` URL returns HTTP `200`.
   - Include a root `config.json` file in the repo storing the active backend tunnel URL so the `github.io` frontend auto-discovers the Altare server without manual user entry.

4. **Direct Altare Server Deployment (API, SSH/SFTP, or Playwright Automation)**
   - Deploy the `backend/` stack directly onto the Altare server using the credentials in `.env`:
     - Prefer direct Pterodactyl/Altare Client API (`/api/client/servers/{ALTARE_SERVER_ID}/files/write` and `/command`) or SSH/SFTP if provided in `.env`.
     - If only web panel login credentials are provided in `.env`, use **Playwright** headless browser automation to log into the Altare panel, upload/write `install.sh`, `start.sh`, `server.py`, and `requirements.txt`, trigger installation, and start the watchdog process.
   - Verify on the live Altare container that `llama-server` (`Qwen2.5-3B-Instruct-abliterated`, `-c 4096 --parallel 2 --cache-type-k q8_0 --cache-type-v q8_0 --no-mmap`), `server.py` (FastAPI SSE queue + Playwright/Trafilatura anti-hallucination pipeline), and `cloudflared` are running within the **4 GB RAM / 1.25 vCPU** ceiling, and update `config.json` in the GitHub repo with the live tunnel URL.

5. **Future AI-Agent Handoff Documentation (`README.md` & `AGENTS.md`)**
   - Write `README.md` and a dedicated **`AGENTS.md`** file in the repository root specifically structured so **future AI coding agents** can immediately understand, maintain, and extend OpenLens without human guesswork. Document:
     - **System Topology & Data Flow:** Exact diagram linking `github.io` (`localStorage` state + `config.json` auto-discovery) → Cloudflare Tunnel → Altare 4 GB container (`server.py` SSE ticket queue → Playwright/Trafilatura grounding → `llama-server`).
     - **Access & Environment Contract:** Every required `.env` variable name, where each service runs (ports `8000` and `8080`), how to rotate the tunnel URL in `config.json`, and how to issue commands/file writes to the Altare server.
     - **Anti-Hallucination & Memory Guardrails:** Explicit rules warning future agents *not* to raise `--parallel` above `2`, disable `--no-mmap`, remove the `asyncio.Semaphore(1)` Chromium lock, or increase model temperature above `0.2` on the 4 GB RAM budget.
     - **API Schema Reference:** Exact JSON request/response payloads for `POST /enqueue`, `GET /stream/{job_id}`, and `GET /health`.