"""A hand-written stand-in site on loopback. It serves tests/fixtures/site only; no YouTube script or page is copied."""

from __future__ import annotations

import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import unquote, urlparse


def serve(root: Path, host: str, port: int, media: Path | None = None) -> ThreadingHTTPServer:
    class Handler(BaseHTTPRequestHandler):
        server_version = "fixture"

        def _send_media(self, file: Path) -> None:
            body = file.read_bytes()
            start, end, code = 0, len(body) - 1, 200
            import re

            match = re.match(r"bytes=(\d*)-(\d*)$", self.headers.get("Range") or "")
            if match and (match.group(1) or match.group(2)):
                if match.group(1):
                    start = int(match.group(1))
                    end = min(int(match.group(2)), len(body) - 1) if match.group(2) else len(body) - 1
                else:
                    start = max(len(body) - int(match.group(2)), 0)
                code = 206
            self.send_response(code)
            self.send_header("Content-Type", "video/mp4")
            self.send_header("Accept-Ranges", "bytes")
            self.send_header("Content-Length", str(end - start + 1))
            if code == 206:
                self.send_header("Content-Range", f"bytes {start}-{end}/{len(body)}")
            self.end_headers()
            self.wfile.write(body[start:end + 1])

        def do_GET(self) -> None:
            path = unquote(urlparse(self.path).path).lstrip("/")
            if path == "fixture.mp4" and media is not None and media.is_file():
                self._send_media(media)
                return
            aliases = {
                "www/watch": "www/watch.html",
                "www/watch/": "www/watch.html",
                "m/watch": "m/watch.html",
                "m/watch/": "m/watch.html",
            }
            candidate = (root / aliases.get(path, path)).resolve()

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
