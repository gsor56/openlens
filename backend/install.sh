#!/usr/bin/env bash
# OpenLens: user-space installer for Debian/Ubuntu containers and hosts.
set -Eeuo pipefail
ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
cd "$ROOT"
mkdir -p runtime/bin runtime/logs models
mkdir -p runtime/tmp
export TMPDIR="$ROOT/runtime/tmp"
export TMP="$TMPDIR"
export TEMP="$TMPDIR"
exec > >(tee -a runtime/logs/install.log) 2>&1
export PATH="$ROOT/runtime/bin:$ROOT/.venv/bin:$PATH"
export PLAYWRIGHT_BROWSERS_PATH="$ROOT/runtime/browsers"
export UV_CACHE_DIR="$ROOT/runtime/uv-cache"
export CMAKE_BUILD_PARALLEL_LEVEL=2
LLAMA_REF="${LLAMA_REF:-218c576c89c83293a58d2d6169a93c0ec39c8b1a}"
DEFAULT_MODEL_URL='https://huggingface.co/mradermacher/Qwen2.5-3B-Instruct-abliterated-GGUF/resolve/main/Qwen2.5-3B-Instruct-abliterated.Q4_K_M.gguf'
MODEL_URL="${MODEL_URL:-$DEFAULT_MODEL_URL}"
if [[ "$MODEL_URL" == "$DEFAULT_MODEL_URL" ]]; then
  export MODEL_SHA256="${MODEL_SHA256:-c771d34ef5ad81f3a2ffb44a747c61de35b7ea2cc1fa522d9613e872a6dfe9eb}"
else
  export MODEL_SHA256="${MODEL_SHA256:-}"
fi
echo "[OpenLens] install started $(date -u +%FT%TZ)"
for cmd in bash git curl tar g++ make; do
  command -v "$cmd" >/dev/null || { echo "Missing $cmd. Host administrator must install build-essential git curl tar."; exit 1; }
done
if ! command -v uv >/dev/null; then
  curl --fail --location --retry 3 https://astral.sh/uv/install.sh -o runtime/uv-install.sh
  UV_INSTALL_DIR="$ROOT/runtime/bin" UV_NO_MODIFY_PATH=1 sh runtime/uv-install.sh
fi
if [[ ! -x .venv/bin/python ]]; then uv venv --python 3.11 .venv; fi
if [[ -f backend/requirements.txt ]]; then
  uv pip install --python .venv/bin/python -r backend/requirements.txt cmake
else
  # Allows deployment to install infrastructure before application files arrive.
  uv pip install --python .venv/bin/python fastapi uvicorn httpx pydantic ddgs trafilatura playwright cmake
fi
if [[ ! -d llama.cpp/.git ]]; then git clone --filter=blob:none --no-checkout https://github.com/ggml-org/llama.cpp.git; fi
git -C llama.cpp fetch --depth 1 origin "$LLAMA_REF"
git -C llama.cpp checkout --detach FETCH_HEAD
cmake -S llama.cpp -B llama.cpp/build -DGGML_NATIVE=ON -DGGML_CUDA=OFF \
  -DLLAMA_CURL=OFF -DLLAMA_OPENSSL=OFF -DLLAMA_BUILD_TESTS=OFF \
  -DLLAMA_BUILD_EXAMPLES=OFF -DLLAMA_BUILD_TOOLS=ON -DLLAMA_BUILD_SERVER=ON \
  -DCMAKE_BUILD_TYPE=Release
cmake --build llama.cpp/build --target llama-server -j 2
if [[ ! -f models/model.gguf ]]; then
  curl --fail --location --retry 5 --continue-at - "$MODEL_URL" -o models/model.gguf.part
  # GGUF magic + minimum expected model size: never treat an error page as weights.
  .venv/bin/python - <<'PY'
from pathlib import Path
import hashlib, os
p = Path('models/model.gguf.part')
with p.open('rb') as f:
    assert f.read(4) == b'GGUF' and p.stat().st_size > 1_000_000_000, 'Invalid model download'
if os.environ.get('MODEL_SHA256'):
    with p.open('rb') as f:
        assert hashlib.file_digest(f, 'sha256').hexdigest() == os.environ['MODEL_SHA256'], 'Model checksum mismatch'
p.rename('models/model.gguf')
PY
fi
case "$(uname -m)" in
  x86_64) CF_ARCH=amd64 ;;
  aarch64|arm64) CF_ARCH=arm64 ;;
  *) echo 'Unsupported Cloudflare architecture'; exit 1 ;;
esac
if [[ ! -x runtime/bin/cloudflared ]]; then
  curl --fail --location --retry 3 "https://github.com/cloudflare/cloudflared/releases/latest/download/cloudflared-linux-$CF_ARCH" -o runtime/bin/cloudflared
  chmod 700 runtime/bin/cloudflared
fi
if [[ "$(id -u)" == 0 ]]; then
  .venv/bin/python -m playwright install --with-deps chromium
else
  .venv/bin/python -m playwright install chromium --only-shell
  # The Node egg lacks some Chromium system libraries. Extract distro packages
  # into runtime/sysroot without root or changing the container's OS.
  if command -v apt >/dev/null && command -v dpkg-deb >/dev/null; then
    mkdir -p runtime/debs runtime/sysroot
    (
      cd runtime/debs
      for package in libatk1.0-0 libatk-bridge2.0-0 libatspi2.0-0 libxcomposite1 \
        libxdamage1 libxfixes3 libxrandr2 libgbm1 libdrm2 libxkbcommon0 \
        libasound2 libcups2 libnspr4 libnss3 libglib2.0-0 libdbus-1-3 \
        libexpat1 libx11-6 libxcb1 libxext6 libpango-1.0-0 libcairo2; do
        apt download "$package" || echo "[OpenLens] optional Chromium package unavailable: $package"
      done
      for package in ./*.deb; do [[ -f "$package" ]] && dpkg-deb -x "$package" ../sysroot; done
    )
  fi
fi
export LD_LIBRARY_PATH="$ROOT/runtime/sysroot/usr/lib/x86_64-linux-gnu:$ROOT/runtime/sysroot/lib/x86_64-linux-gnu:${LD_LIBRARY_PATH:-}"
if .venv/bin/python - <<'PY'
from playwright.sync_api import sync_playwright
with sync_playwright() as p:
    b = p.chromium.launch(headless=True, args=['--no-sandbox','--disable-dev-shm-usage','--disable-gpu'])
    page = b.new_page()
    page.set_content('<title>OpenLens browser check</title>')
    assert page.title() == 'OpenLens browser check'
    b.close()
PY
then
  echo '[OpenLens] Chromium smoke test passed'
  touch runtime/browser-ready
else
  echo '[OpenLens] Chromium unavailable: fast-search mode remains available. See install.log.'
  rm -f runtime/browser-ready
fi
uv cache clean || true
date -u +%FT%TZ > runtime/install-complete
echo '[OpenLens] infrastructure installed; run bash backend/start.sh'
