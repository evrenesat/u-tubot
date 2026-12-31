"""A hand-written stand-in site on loopback. It serves tests/fixtures/site only; no YouTube script or page is copied."""

from __future__ import annotations

import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import parse_qs, unquote, urlparse


def serve(root: Path, host: str, port: int) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "fixture"

        def do_GET(self) -> None:
            parsed = urlparse(self.path)
            path = unquote(parsed.path).lstrip("/")
            query = parse_qs(parsed.query)
            candidate = (root / path).resolve()

            # The watch fixture is served at the watch path, so the page URL has the shape site.js recognises.
            if path == "watch" and not candidate.is_file():
                page = "watch-captions.html" if "captions" in query else "watch-live.html"
                candidate = (root / "www" / page).resolve()

            # A held caption read: the page's own timedtext request waits longer than the extension's few-second limit.
            if path == "api/timedtext-slow":
                time.sleep(6.0)
                candidate = (root / "api" / "timedtext").resolve()

            if not candidate.is_file() or root.resolve() not in candidate.parents:
                self.send_error(404)
                return

            body = candidate.read_bytes()
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8" if candidate.suffix == ".html" else "application/octet-stream")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *_args) -> None:
            return

    return ThreadingHTTPServer((host, port), Handler)
