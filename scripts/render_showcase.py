"""Small local capture receiver for the Playwright-driven product renderer."""
from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
import json

ROOT = Path(__file__).resolve().parents[1]
KINDS = {"chat", "research", "live", "vm"}


class Handler(SimpleHTTPRequestHandler):
    def __init__(self, *args, **kwargs):
        super().__init__(*args, directory=str(ROOT), **kwargs)

    def do_POST(self):
        request = urlsplit(self.path)
        kind = parse_qs(request.query).get("kind", [""])[0]
        length = int(self.headers.get("Content-Length", "0"))
        if kind not in KINDS or request.path not in {"/capture/video", "/capture/poster"} or not 0 < length < 8_000_000:
            self.send_error(400)
            return
        if self.headers.get("Origin") != "http://127.0.0.1:8766":
            self.send_error(403)
            return
        if request.path.endswith("video"):
            destination = ROOT / "local-ops" / "showcase" / f"{kind}.webm"
        else:
            destination = ROOT / "assets" / "screenshots" / f"showcase-{kind}.png"
        destination.parent.mkdir(parents=True, exist_ok=True)
        destination.write_bytes(self.rfile.read(length))
        response = json.dumps({"saved": destination.relative_to(ROOT).as_posix(), "bytes": length}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(response)))
        self.end_headers()
        self.wfile.write(response)


if __name__ == "__main__":
    ThreadingHTTPServer(("127.0.0.1", 8766), Handler).serve_forever()
