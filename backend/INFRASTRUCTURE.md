# OpenLens infrastructure handoff

## Verified target

The existing Altare **OpenLens** server is a Node.js 20 template container in
Singapore, with 4,096 MB RAM, 125% CPU and **15,360 MB disk**, not the 20 GB
assumed by the original build prompt. Its image is
`ghcr.io/pelican-eggs/yolks:nodejs_20`. The container runs as an unprivileged
user in `/home/container`; systemd and root package installation are unavailable.
The public image Dockerfile includes Python 3, build-essential, Git, curl and tar.

The Altare console is `https://console.altare.gg`, and API base is
`https://console.altare.gg/api`. The former `panel.altare.gg` address failed with
HTTP 521 and is not used. API calls use `Authorization: Bearer <ALTARE_API_KEY>`.
Tokens can be inspected without revealing their value at `GET /api-tokens/self`.
Use the returned `team.id` as `ALTARE_TENANT_ID`; `GET /tenants/{team}/servers`
returns the **UUID** required as `ALTARE_SERVER_ID`. Numeric legacy IDs and the
Pterodactyl short identifier are not interchangeable with this UUID.

## Install and run

```bash
git clone https://github.com/gsor56/openlens.git
cd openlens
bash backend/install.sh
bash backend/start.sh
```

The installer uses a user-local uv executable and a Python 3.11 virtual
environment. It compiles a pinned llama.cpp commit using at most two compiler
jobs, downloads the Qwen2.5-3B-Instruct-abliterated Q4_K_M model at install time,
installs cloudflared and Playwright Chromium, and smoke-tests Chromium. A custom
`MODEL_URL` can select a compatible GGUF, including an appropriate
Llama-3.2-3B-Instruct-abliterated quantization, after checking its license and
memory needs. Models are not committed to GitHub.

For nonroot containers, Chromium libraries are downloaded from the container's
distribution repositories and extracted under `runtime/sysroot`; `LD_LIBRARY_PATH`
is set only for the OpenLens services. Missing packages are reported honestly in
the install log. A successful Chromium check creates `runtime/browser-ready`.
Failure does not prove live page reading works: inspect the log and test a real
web-grounded query before declaring browser readiness.

`start.sh` supervises three application services and a small diagnostic sampler,
restarting a failed process after three seconds. llama-server is reachable only
at `127.0.0.1:8080`; FastAPI listens at
loopback port 8000; cloudflared provides HTTPS. The API runs one uvicorn worker
with access logging disabled and does not trust arbitrary proxy headers.
`TRUST_CLOUDFLARE_HEADERS=1` accepts the visitor IP only from the loopback
cloudflared connection. Do not enable this setting with a publicly bound API.

The model uses one inference thread and one batch thread, an 85% single-core CPU budget, a **single** inference slot, 4,096 tokens of
context, q8 KV caches and `--load-mode none` (the current equivalent of `--no-mmap`). This resolves the original prompts'
conflicting `--parallel 1` / `--parallel 2` directives conservatively: llama.cpp
can split total context across slots, and the FIFO application already runs only
one generation at once. Never increase slots above two or remove `--load-mode none` (the current equivalent of `--no-mmap`)
without remeasuring memory and context behavior. Do not remove the backend's
single Chromium lock or increase generation temperature above 0.2.

Set `CLOUDFLARE_TUNNEL_TOKEN` for a named tunnel. `CLOUDFLARED_TOKEN` is accepted
as a compatibility alias. Tokens are passed through the environment, not argv.
Without a token, the script creates a Quick Tunnel. Its URL changes on restart:
read the HTTPS address from `runtime/logs/tunnel.log`, verify `/health`, and update
root `config.json` on GitHub. Named tunnels are preferable for a stable address.
Neither Quick Tunnels nor free-tier compute establish a 24/7 availability SLA.

Optional `OPENLENS_API_SECRET` is exported as `API_SECRET` by `start.sh`.
Keep all credentials in deployment environment variables or an excluded `.env`;
the shell scripts do not automatically execute `.env` as shell code. Public
browser visitors can inspect any credential delivered to their browser, so a
shared frontend API secret is not a substitute for a real public-service auth
and abuse prevention design.

## Altare API operations

All server endpoints start with
`/tenants/{ALTARE_TENANT_ID}/servers/{ALTARE_SERVER_ID}`.

| Operation | Method and suffix | Body / query |
| --- | --- | --- |
| Details | `GET /details` | none |
| List folder | `GET /files` | `?path=/` |
| Read text | `GET /files/contents` | `?path=/runtime/logs/install.log` |
| Write text | `POST /files/write` | `{"path":"/backend/server.py","content":"..."}` |
| Create folder | `POST /files/directories` | `{"path":"/","name":"backend"}` |
| Read startup | `GET /startup` | none |
| Set startup | `PATCH /startup` | `{"dockerImage":"ghcr.io/pelican-eggs/yolks:nodejs_20","startup":"bash /home/container/boot.sh"}` |
| Start | `POST /power` | `{"signal":"start"}` |

The API requires `dockerImage` when changing startup on this template, despite
the documentation implying it may be omitted. Preserve the previous startup
configuration privately before changing it; environment fields can contain
secrets. Do not upload a full startup response to the public repository.

The existing server is **not** an Altare Git-deployed app (`git: null`). Its
template offers `GIT_ADDRESS`, `BRANCH`, `USERNAME`, `AUTO_UPDATE` environment
variables, but merely setting these does not create an Altare native Git app or
clone a repository during the custom shell startup. Code must be copied using
the Files API or explicitly cloned/pulled. Git-deploy endpoints return 404 for
this template. Do not claim GitHub auto-deployment is enabled until independently
verified.

## Files and diagnostics

- `runtime/logs/bootstrap.log`: bootstrap and install output.
- `runtime/logs/install.log`: dependency, compilation and browser check output.
- `runtime/logs/llama.log`: model loading and inference runtime diagnostics.
- `runtime/logs/api.log`: FastAPI errors and startup output (no access log).
- `runtime/logs/tunnel.log`: tunnel connectivity and temporary public URL.
- `runtime/status.json`: latest service PIDs, RSS, cgroup usage/limit/peak and health.
- `runtime/install-complete`: successful infrastructure install timestamp.
- `runtime/browser-ready`: Chromium smoke-test success marker.

These paths, `.venv`, `llama.cpp`, `models`, caches and weights belong on the
server and must be ignored by Git. No chat database is created. The browser
keeps conversation history in localStorage; API jobs remain temporarily in RAM.
If the container is stopped or evicted, the shell watchdog cannot restart it;
only the hosting control plane can do that.

## References

- [Altare API](https://docs.altare.gg/altare-api)
- [Apps and startup](https://docs.altare.gg/altare-api/apps)
- [Files API](https://docs.altare.gg/altare-api/files)
- [Node.js image definition](https://github.com/pelican-eggs/yolks/blob/master/nodejs/20/Dockerfile)
- [Model repository and upstream license](https://huggingface.co/mradermacher/Qwen2.5-3B-Instruct-abliterated-GGUF)

## Model CPU budget

The user's latest preference is lower normal-chat CPU use. The default runtime now uses `-t 1 -tb 1`, OMP_NUM_THREADS=1 and `backend/cpu_limit.py --percent 85`. The limiter meters Linux `/proc` process CPU time with a small token bucket and SIGSTOP/SIGCONT on its child group. It is not a container-wide hard quota: the API, search libraries, browser and tunnel remain outside it. It may slow generation, and browser work can still raise total CPU above normal-chat observations. MODEL_CPU_PERCENT is clamped to 10–90. Always resume before terminating a paused child. `runtime/status.json` includes cgroup cpu.stat and per-service CPU seconds for measurement.
