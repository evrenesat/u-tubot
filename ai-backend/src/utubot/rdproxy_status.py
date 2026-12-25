"""The server's Real-Debrid proxy as the admin status shows it: off, invalid, reachable or unreachable.

Only the proxy is contacted (one TCP connect, never Real-Debrid), and nothing of the address, its host, its port or
its login enters the answer.
"""

from __future__ import annotations

import asyncio
from urllib.parse import urlsplit

from .config import WatchedCutsConfig
from .urlguard import RD_PROXY_SCHEMES, RdProxyInvalid, check_rd_proxy_url

OFF, INVALID, REACHABLE, UNREACHABLE = "off", "invalid", "reachable", "unreachable"


def _endpoint(proxy_url: str) -> tuple[str, int]:
    """Host and port of a valid proxy address; RdProxyInvalid for an address without a port or with another scheme."""
    check_rd_proxy_url(proxy_url)
    try:
        split = urlsplit(proxy_url)
        host, port = split.hostname, split.port
    except ValueError:
        raise RdProxyInvalid() from None
    if split.scheme.lower() not in RD_PROXY_SCHEMES or not host or port is None:
        raise RdProxyInvalid()
    return host, port


async def rd_proxy_status(watched: WatchedCutsConfig) -> dict[str, str]:
    proxy_url = watched.rd_proxy_url()
    if proxy_url is None:
        return {"state": OFF}
    try:
        host, port = _endpoint(proxy_url)
    except RdProxyInvalid:
        return {"state": INVALID}
    try:
        _, writer = await asyncio.wait_for(
            asyncio.open_connection(host, port), watched.film_rd_proxy_probe_s
        )
    except (OSError, TimeoutError):
        return {"state": UNREACHABLE}
    writer.close()
    return {"state": REACHABLE}
