"""The admin MCP endpoint: a stateless JSON-RPC 2.0 route on `POST /mcp` (`ai/CONTRACT.md`, "MCP endpoint").

The first, smallest surface of `ai/MCP_CONFIG_PLAN.md`: two admin tools over the server settings registry
(`server_settings.py`). Not the SDK's ASGI app: the existing token check (`d.admin_user`) and the audit token id are
reused, and every POST answers with one JSON body. A client that speaks Streamable HTTP can talk to a server that
answers every POST with one JSON body. Off until `[mcp] enabled = true`; admin only.
"""

from __future__ import annotations

import json
from typing import Any

from fastapi import Depends, FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse, Response

from .auth import CONFIG_TOKEN_ID
from .config import UserConfig
from .server_settings import ServerSettingsError
from .webroutes import Deps

OFF_TEXT = "the mcp endpoint is off on this server"

PARSE_ERROR = -32700
INVALID_REQUEST = -32600
METHOD_NOT_FOUND = -32601

TOOLS: list[dict[str, Any]] = [
    {
        "name": "server_settings_list",
        "description": (
            "List every server setting of the [research] section: its value, default, source "
            "(config or overlay), type, apply (live or restart) and whether a restart is needed."
        ),
        "inputSchema": {"type": "object", "properties": {}, "additionalProperties": False},
    },
    {
        "name": "server_settings_set",
        "description": (
            "Change server settings of the [research] section: one object of setting key "
            "(section.field) to the new value, or null to remove the change so the config.toml "
            "value applies again. All changes are validated as one configuration, stored in one "
            "transaction and audited."
        ),
        "inputSchema": {
            "type": "object",
            "properties": {
                "changes": {
                    "type": "object",
                    "description": "Setting key to the new value, or null to remove the change.",
                }
            },
            "required": ["changes"],
            "additionalProperties": False,
        },
    },
]


class _RpcError(Exception):
    def __init__(self, code: int, message: str):
        super().__init__(message)
        self.code, self.message = code, message


def _error(req_id: Any, code: int, message: str) -> dict[str, Any]:
    return {"jsonrpc": "2.0", "id": req_id, "error": {"code": code, "message": message}}


def install_mcp_routes(app: FastAPI, d: Deps) -> None:
    svc = d.svc
    cfg = svc.cfg

    async def admin_guard(request: Request) -> UserConfig:
        """The admin token check first, then the flag: an unauthenticated caller is answered 401
        whatever the flag says (tests/test_webui.py requires that of every data route), and an
        authenticated one gets the 404 while the endpoint is off."""
        admin = await d.admin_user(request)
        if not cfg.mcp.enabled:
            raise HTTPException(404, OFF_TEXT)
        return admin

    def token_id_of(request: Request) -> str:
        principal = getattr(request.state, "principal", None)
        return principal.token_id if principal is not None else CONFIG_TOKEN_ID

    def tool_result(params: Any, admin: UserConfig, token_id: str) -> dict[str, Any]:
        """Run one tool; a refusal is `isError: true` with its message, never a JSON-RPC error."""
        params = params if isinstance(params, dict) else {}
        name = params.get("name")
        arguments = params.get("arguments")
        try:
            if name == "server_settings_list":
                result: Any = svc.server_settings.document()
            elif name == "server_settings_set":
                changes = arguments.get("changes") if isinstance(arguments, dict) else None
                result = svc.server_settings.change(changes, by=admin.name, token_id=token_id)
            else:
                raise ServerSettingsError(f"unknown tool {name}")
        except ServerSettingsError as exc:
            return {"content": [{"type": "text", "text": str(exc)}], "isError": True}
        return {"content": [{"type": "text", "text": json.dumps(result)}], "isError": False}

    def dispatch(method: str, params: Any, admin: UserConfig, request: Request) -> Any:
        if method == "initialize":
            return {
                "protocolVersion": cfg.mcp.protocol_version,
                "capabilities": {"tools": {}},
                "serverInfo": {"name": cfg.mcp.server_name, "version": svc.build.version},
            }
        if method == "ping":
            return {}
        if method == "tools/list":
            return {"tools": TOOLS}
        if method == "tools/call":
            return tool_result(params, admin, token_id_of(request))
        raise _RpcError(METHOD_NOT_FOUND, f"unknown method {method}")

    @app.post("/mcp")
    async def mcp_post(request: Request, admin: UserConfig = Depends(admin_guard)) -> Response:
        try:
            body = await request.json()
        except ValueError:
            return JSONResponse(_error(None, PARSE_ERROR, "body must be JSON"), status_code=400)
        if not isinstance(body, dict):
            return JSONResponse(
                _error(None, INVALID_REQUEST, "one JSON-RPC object, not a batch"), status_code=400
            )
        req_id = body.get("id")
        method = body.get("method")
        if "id" not in body:
            return Response(status_code=202)
        if not isinstance(method, str):
            return JSONResponse(_error(req_id, INVALID_REQUEST, "method must be text"))
        try:
            result = dispatch(method, body.get("params"), admin, request)
        except _RpcError as exc:
            return JSONResponse(_error(req_id, exc.code, exc.message))
        return JSONResponse({"jsonrpc": "2.0", "id": req_id, "result": result})

    @app.get("/mcp")
    async def mcp_get(admin: UserConfig = Depends(admin_guard)) -> Response:
        return JSONResponse(
            {"error": "no server-initiated stream: POST /mcp only"},
            status_code=405,
            headers={"Allow": "POST"},
        )

    @app.delete("/mcp")
    async def mcp_delete(admin: UserConfig = Depends(admin_guard)) -> Response:
        return JSONResponse(
            {"error": "there is no session to end: POST /mcp only"},
            status_code=405,
            headers={"Allow": "POST"},
        )
