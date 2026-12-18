"""The home proxy for Real-Debrid traffic (`[cuts.watched] rd_proxy_*`).

Only Real-Debrid hosts are proxied; YouTube, the backend and other services keep their direct path. When the proxy is
enabled, an unusable address or an unreachable proxy is `RdProxyUnreachable`; there is never a direct fallback. The
username and password come from environment variables named in the config, never from config.toml or a log line.
"""

from __future__ import annotations

import os
from urllib.parse import urlsplit

import httpx

UNREACHABLE = "Real-Debrid proxy unreachable"
RD_HOST_SUFFIXES = ("real-debrid.com", "rdeb.io", "debrid.it")


class RdProxyUnreachable(RuntimeError):
    """The configured proxy could not be reached (or its address is unusable)."""

    def __init__(self):
        super().__init__(UNREACHABLE)


def is_rd_host(host: str | None) -> bool:
    if not host:
        return False
    lower = host.lower().rstrip(".")
    return any(lower == suffix or lower.endswith("." + suffix) for suffix in RD_HOST_SUFFIXES)


class RdProxy:
    def __init__(self, url: str = "", username: str = "", password: str = ""):
        self.url = (url or "").strip()
        self.username = (username or "").strip()
        self.password = (password or "").strip()
        self.scheme = ""
        self.host = ""
        self.port = 0
        self.valid = False
        self.normalized_url = ""
        self._parse()

    def _parse(self) -> None:
        if not self.url:
            return
        split = urlsplit(self.url)
        scheme = split.scheme.lower()
        if scheme not in ("http", "socks5"):
            return
        try:
            port = split.port
        except ValueError:
            return
        host = split.hostname
        if not host or port is None or not (1 <= port <= 65535):
            return
        if split.username is not None or split.password is not None:
            return
        if split.path not in ("", "/") or split.query or split.fragment:
            return
        self.scheme = scheme
        self.host = host
        self.port = port
        self.valid = True
        self.normalized_url = f"{scheme}://{split.netloc}"

    @classmethod
    def from_watched(cls, watched) -> RdProxy | None:
        if not getattr(watched, "rd_proxy_enabled", False):
            return None
        username_env = getattr(watched, "rd_proxy_username_env", "")
        password_env = getattr(watched, "rd_proxy_password_env", "")
        username = os.environ.get(username_env, "") if username_env else ""
        password = os.environ.get(password_env, "") if password_env else ""
        return cls(getattr(watched, "rd_proxy_url", ""), username, password)

    def matches(self, url: httpx.URL) -> bool:
        return is_rd_host(url.host)

    def httpx_proxy(self) -> httpx.Proxy:
        if not self.valid:
            raise RdProxyUnreachable()
        auth = (self.username, self.password) if (self.username or self.password) else None
        return httpx.Proxy(self.normalized_url, auth=auth)
