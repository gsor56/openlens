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
environment. It compiles the pinned llama.cpp commit with native CPU tuning and
weight repacking, using at most two compiler jobs. It provisions the pinned
Qwen3 1.7B Fast weight, installs cloudflared and Playwright Chromium, and
smoke-tests Chromium. The 30B GGUF never belongs on Altare. No weights are
committed to GitHub or downloaded to the workstation for deployment.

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

The validated defaults are one decode thread, two batch threads, disabled
thread polling, a 105% model CPU budget, a single inference slot, 4,096 tokens
of context and q8 KV caches. Fast uses `--load-mode none`. The 4B switch API has
been removed. Do not change slots or loading modes without
remeasuring memory and throughput. The server writes CPU flags to
`runtime/logs/cpu.log`. See `docs/STATUS.md` for the direct and public benchmarks.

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
only the hosting control plane can do that. Resume checks with a real public
`/health` and a streamed Fast request, not process IDs alone.

## GPU add-on

Prepare the private Dataset and attach it to the kernel before enabling wake.
The exact environment contract and staging order are in [the README](../README.md#deploy-on-altare-and-kaggle).
Prefer a stable Altare URL for worker registration and presence checks. The
router can discover a Quick Tunnel via local metrics, but restarting Altare
still invalidates old discovery URLs. The bootstrap installs the pinned Kaggle
CLI and its undeclared `six` dependency when wake credentials are configured.
An unattended worker receives an expiring registration token in its private
revision; Kaggle Secrets are only for manual pairing. A fixture does not prove
real two-T4 allocation, CUDA compatibility, or a registered inference route.

On the Node template, `scripts/altare_ops.py --env <private-env> upload` uploads
only the runtime allowlist, including the GPU/presence modules and kernel
template. Run its `verify` action before requesting a restart. Neither action
changes startup settings or sends a power signal. For a rotating tunnel,
publish a replacement `config.json` only after verifying health and a real
browser-origin connection. Keep the previous working runtime available for rollback.

## References

- [Altare API](https://docs.altare.gg/altare-api)
- [Apps and startup](https://docs.altare.gg/altare-api/apps)
- [Files API](https://docs.altare.gg/altare-api/files)
- [Node.js image definition](https://github.com/pelican-eggs/yolks/blob/master/nodejs/20/Dockerfile)
- [30B model repository and upstream license](https://huggingface.co/mradermacher/Qwen3-30B-A3B-abliterated-GGUF)
- [Kaggle CLI kernel metadata](https://github.com/Kaggle/kaggle-api/blob/main/docs/kernels_metadata.md)

## Model CPU budget

The default runtime uses `-t 1 -tb 2 --poll 0 --poll-batch 0`, `OMP_NUM_THREADS=1` and `backend/cpu_limit.py --percent 105`. The limiter meters Linux `/proc` process CPU time with a small token bucket and SIGSTOP/SIGCONT on its child group. It does not cap API, retrieval, or tunnel CPU. `MODEL_CPU_PERCENT` is clamped to 10–105. Always resume before terminating a paused child. `runtime/status.json` includes cgroup CPU and memory observations; an idle sample is not a peak benchmark.
