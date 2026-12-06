"""Reader through the research browser: the official Playwright MCP server over Streamable HTTP.

Only two tool calls are ever sent: `browser_navigate(url)` and `browser_snapshot()` (no filename). The session is
opened with `initialize` and `notifications/initialized`; the server's `Mcp-Session-Id` goes on every later call, and
an answer may be JSON or a `text/event-stream`. A lost session (404, or 400 naming the session) is re-initialized once.
One process-wide lock lets one browser task run at a time; a caller waits `reader_wait_s` for its turn, and a read
is cut at `reader_timeout_s`. The bearer token comes from the environment variable named in `[research]`; it is never
logged or put in an exception. Login detection and URL safety are not here (they wrap this client).
"""

from __future__ import annotations

import asyncio
import json
import os
import re
from typing import Any

import httpx

from .config import Config, ResearchConfig

PROTOCOL_VERSION = "2025-06-18"
CLIENT_NAME = "utubot"
CLIENT_VERSION = "1"
NAVIGATE = "browser_navigate"
SNAPSHOT = "browser_snapshot"
SESSION_HEADER = "Mcp-Session-Id"
PAGE_URL = re.compile(r"Page URL:\s*(\S+)")

_gate: dict[str, Any] = {"loop": None, "lock": None}


def _browser_lock() -> asyncio.Lock:
    loop = asyncio.get_running_loop()
    if _gate["loop"] is not loop:
        _gate["loop"] = loop
        _gate["lock"] = asyncio.Lock()
    return _gate["lock"]


class ReaderError(Exception):
    """A read that did not come back. `outcome` is `busy`, `timeout`, `unavailable` or `failed`."""

    def __init__(self, outcome: str, message: str) -> None:
        super().__init__(message)
        self.outcome = outcome


class _SessionGone(Exception):
    pass


class WebReader:
    def __init__(
        self,
        cfg: ResearchConfig,
        url: str,
        token: str,
        *,
        transport: httpx.AsyncBaseTransport | None = None,
    ) -> None:
        self._cfg = cfg
        self._url = url
        self._token = token
        self._http = httpx.AsyncClient(transport=transport, timeout=cfg.reader_timeout_s)
        self._session: str | None = None
        self._next_id = 0

    @classmethod
    def from_config(
        cls, config: Config, *, transport: httpx.AsyncBaseTransport | None = None
    ) -> WebReader:
        cfg = config.research
        if not cfg.browser_mcp_url:
            raise ReaderError("unavailable", "no research browser is configured")
        token = os.environ.get(cfg.browser_token_env) if cfg.browser_token_env else None
        if not token:
            raise ReaderError("unavailable", "the research browser token is not set")
        return cls(cfg, cfg.browser_mcp_url, token, transport=transport)

    async def aclose(self) -> None:
        await self._http.aclose()

    async def read(self, url: str) -> tuple[str, str]:
        """Open `url` in the shared browser and return (final URL, snapshot text)."""
        try:
            await asyncio.wait_for(_browser_lock().acquire(), self._cfg.reader_wait_s)
        except TimeoutError:
            raise ReaderError("busy", "the research browser is busy with another read") from None
        try:
            return await asyncio.wait_for(self._read(url), self._cfg.reader_timeout_s)
        except TimeoutError:
            raise ReaderError("timeout", "the research browser did not finish the read") from None
        finally:
            _browser_lock().release()

    async def _read(self, url: str) -> tuple[str, str]:
        if self._session is None:
            await self._initialize()
        navigated = await self._tool(NAVIGATE, {"url": url})
        snapshot = await self._tool(SNAPSHOT, {})
        found = PAGE_URL.search(snapshot) or PAGE_URL.search(navigated)
        return (found.group(1) if found else url), snapshot

    async def _tool(self, name: str, arguments: dict[str, Any]) -> str:
        try:
            return await self._call_tool(name, arguments)
        except _SessionGone:
            self._session = None
            await self._initialize()
        try:
            return await self._call_tool(name, arguments)
        except _SessionGone:
            self._session = None
            raise ReaderError("failed", "the research browser session was lost twice") from None

    async def _initialize(self) -> None:
        result, reply = await self._request(
            "initialize",
            {
                "protocolVersion": PROTOCOL_VERSION,
                "capabilities": {},
                "clientInfo": {"name": CLIENT_NAME, "version": CLIENT_VERSION},
            },
        )
        session = reply.headers.get(SESSION_HEADER)
        if not session:
            raise ReaderError("failed", "the research browser gave no session")
        self._session = session
        await self._notify("notifications/initialized")

    async def _call_tool(self, name: str, arguments: dict[str, Any]) -> str:
        result, _ = await self._request("tools/call", {"name": name, "arguments": arguments})
        if not isinstance(result, dict):
            raise ReaderError("failed", "the research browser sent no result")
        if result.get("isError"):
            raise ReaderError("failed", "the research browser could not run the step")
        content = result.get("content") or []
        return "\n".join(
            str(part.get("text", ""))
            for part in content
            if isinstance(part, dict) and part.get("type") == "text"
        )

    async def _request(self, method: str, params: dict[str, Any]) -> tuple[Any, httpx.Response]:
        self._next_id += 1
        request_id = self._next_id
        body = {"jsonrpc": "2.0", "id": request_id, "method": method, "params": params}
        response = await self._post(body, method)
        return self._result(response, request_id), response

    async def _notify(self, method: str) -> None:
        await self._post({"jsonrpc": "2.0", "method": method}, method)

    async def _post(self, body: dict[str, Any], method: str) -> httpx.Response:
        headers = {
            "Accept": "application/json, text/event-stream",
            "Content-Type": "application/json",
            "Authorization": f"Bearer {self._token}",
            "MCP-Protocol-Version": PROTOCOL_VERSION,
        }
        if self._session is not None:
            headers[SESSION_HEADER] = self._session
        try:
            response = await self._http.post(self._url, json=body, headers=headers)
        except httpx.HTTPError:
            raise ReaderError("unavailable", "the research browser did not answer") from None
        status = response.status_code
        if status in (401, 403):
            raise ReaderError("unavailable", "the research browser refused the token")
        if self._session is not None and (
            status == 404 or (status == 400 and "session" in response.text.lower())
        ):
            raise _SessionGone()
        if status >= 400:
            raise ReaderError("failed", f"the research browser answered {status} to {method}")
        return response

    def _result(self, response: httpx.Response, request_id: int) -> Any:
        if "text/event-stream" in response.headers.get("content-type", ""):
            messages = _sse_messages(response.text)
        else:
            try:
                parsed = response.json()
            except ValueError:
                raise ReaderError("failed", "the research browser sent no JSON") from None
            messages = parsed if isinstance(parsed, list) else [parsed]
        for message in messages:
            if not isinstance(message, dict) or message.get("id") != request_id:
                continue
            if "error" in message:
                raise ReaderError("failed", "the research browser returned an error")
            return message.get("result")
        raise ReaderError("failed", "the research browser sent no answer to the request")


def _sse_messages(text: str) -> list[Any]:
    messages: list[Any] = []
    data: list[str] = []
    for line in text.splitlines() + [""]:
        if line.startswith("data:"):
            data.append(line[5:].lstrip())
        elif not line.strip() and data:
            try:
                messages.append(json.loads("\n".join(data)))
            except ValueError:
                pass
            data = []
    return messages
