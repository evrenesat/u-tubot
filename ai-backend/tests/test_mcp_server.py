"""The admin MCP endpoint: stateless JSON-RPC 2.0 on `POST /mcp`; admin only; off until `[mcp] enabled`.

See `ai/CONTRACT.md` ("MCP endpoint") and `ai/MCP_CONFIG_PLAN.md`.
"""

from __future__ import annotations

import json

from tests.conftest import OTHER_TOKEN, TOKEN, anon_client


def rpc(method: str, *, rid: object = 1, params: object = None) -> dict:
    body: dict = {"jsonrpc": "2.0", "method": method}
    if rid is not None:
        body["id"] = rid
    if params is not None:
        body["params"] = params
    return body


async def post(env, payload=None, *, token=TOKEN, raw=None):
    headers = {
        "Content-Type": "application/json",
        "Accept": "application/json, text/event-stream",
    }
    if token is not None:
        headers["Authorization"] = f"Bearer {token}"
    if raw is not None:
        return await env.client.post("/mcp", content=raw, headers=headers)
    return await env.client.post("/mcp", json=payload, headers=headers)


def call(name: str, arguments: dict) -> dict:
    return rpc("tools/call", params={"name": name, "arguments": arguments})


async def test_the_route_is_a_404_while_the_flag_is_off(env):
    assert env.cfg.mcp.enabled is False
    r = await post(env, rpc("tools/list"))
    assert r.status_code == 404


async def test_the_endpoint_is_admin_only(env):
    client = anon_client(env)
    r = await client.post(
        "/mcp", json=rpc("tools/list")
    )  # flag still off: the token check comes first
    assert r.status_code == 401
    env.cfg.mcp.enabled = True
    r = await post(env, rpc("tools/list"), token=OTHER_TOKEN)
    assert r.status_code == 403
    r = await client.post("/mcp", json=rpc("tools/list"))
    assert r.status_code == 401


async def test_initialize_reports_the_configured_version_and_name(env):
    env.cfg.mcp.enabled = True
    env.cfg.mcp.protocol_version = "2025-03-26"
    env.cfg.mcp.server_name = "utubot-test"
    r = await post(env, rpc("initialize"))
    result = r.json()["result"]
    assert result["protocolVersion"] == "2025-03-26"
    assert result["capabilities"] == {"tools": {}}
    assert result["serverInfo"]["name"] == "utubot-test"
    assert result["serverInfo"]["version"]


async def test_the_initialized_notification_is_a_202_with_no_body(env):
    env.cfg.mcp.enabled = True
    r = await post(env, rpc("notifications/initialized", rid=None))
    assert r.status_code == 202
    assert r.content == b""


async def test_tools_list_names_exactly_the_two_tools(env):
    env.cfg.mcp.enabled = True
    r = await post(env, rpc("tools/list"))
    tools = r.json()["result"]["tools"]
    assert [t["name"] for t in tools] == ["server_settings_list", "server_settings_set"]
    assert all(t["inputSchema"]["type"] == "object" for t in tools)


async def test_the_list_tool_returns_the_document(env):
    env.cfg.mcp.enabled = True
    r = await post(env, call("server_settings_list", {}))
    body = r.json()["result"]
    assert body["isError"] is False
    doc = json.loads(body["content"][0]["text"])
    assert any(i["key"] == "research.read_pages" for i in doc["settings"])


async def test_the_set_tool_changes_and_audits(env):
    env.cfg.mcp.enabled = True
    r = await post(env, call("server_settings_set", {"changes": {"research.read_pages": 1}}))
    body = r.json()["result"]
    assert body["isError"] is False
    assert json.loads(body["content"][0]["text"])["restart_needed"] is False
    assert env.svc.research.cfg.research.read_pages == 1
    row = env.svc.db.one("SELECT * FROM server_settings_audit")
    assert row["by_user"] == "owner"
    assert row["token_id"] != TOKEN


async def test_a_bad_value_is_a_tool_error_and_writes_no_row(env):
    env.cfg.mcp.enabled = True
    r = await post(env, call("server_settings_set", {"changes": {"research.read_pages": -1}}))
    body = r.json()["result"]
    assert body["isError"] is True
    assert "research.read_pages" in body["content"][0]["text"]
    assert env.svc.research.cfg.research.read_pages == 3
    assert env.svc.db.one("SELECT * FROM server_settings_audit") is None


async def test_an_unknown_method_is_a_rpc_error(env):
    env.cfg.mcp.enabled = True
    r = await post(env, rpc("no/such/method"))
    assert r.json()["error"]["code"] == -32601


async def test_invalid_json_is_a_400_parse_error(env):
    env.cfg.mcp.enabled = True
    r = await post(env, raw=b"{not json")
    assert r.status_code == 400
    assert r.json()["error"]["code"] == -32700


async def test_get_and_delete_are_405(env):
    env.cfg.mcp.enabled = True
    assert (await env.client.get("/mcp")).status_code == 405
    assert (await env.client.delete("/mcp")).status_code == 405
