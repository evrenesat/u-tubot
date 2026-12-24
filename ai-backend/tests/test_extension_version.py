"""The server learns which extension version each paired browser runs (UTB-1641).

The extension carries its manifest version in `X-Utubot-Extension-Version` on every call; the server keeps the
last version and the time it was reported per paired device, and an admin reads them from
`GET /v1/admin/browsers` (and from `utubot user devices`). A TV, the phone and a browser that has not reported
are not in that list.
"""

from __future__ import annotations

from tests.conftest import OTHER_TOKEN
from tests.test_voice_api import as_device, pair_device
from utubot.auth import EXTENSION_VERSION_HEADER

VERSION = "0.0.10"


async def report(env, token: str, version: str | None):
    """One authenticated call of a paired browser, carrying the version header when it has one."""
    headers = {} if version is None else {EXTENSION_VERSION_HEADER: version}
    return await as_device(env, token).get("/v1/me", headers=headers)


async def browsers(env) -> list[dict]:
    return (await env.client.get("/v1/admin/browsers")).json()["browsers"]


async def test_a_paired_browser_reports_its_version_and_the_server_returns_it(env):
    _, token = await pair_device(env, "Firefox (desktop)")
    assert (await report(env, token, VERSION)).status_code == 200

    listed = await browsers(env)
    assert len(listed) == 1
    assert listed[0]["device"] == "Firefox (desktop)"
    assert listed[0]["ext_version"] == VERSION
    assert listed[0]["ext_seen_at"] > 0
    assert listed[0]["user"] == "owner"


async def test_a_device_that_never_reported_is_not_a_browser(env):
    _, token = await pair_device(env, "Living room TV")
    assert (await report(env, token, None)).status_code == 200
    assert await browsers(env) == []


async def test_the_last_reported_version_is_the_one_that_stands(env):
    _, token = await pair_device(env, "Firefox (desktop)")
    await report(env, token, "0.0.10")
    first = (await browsers(env))[0]["ext_seen_at"]
    await report(env, token, "0.0.11")

    listed = await browsers(env)
    assert [row["ext_version"] for row in listed] == ["0.0.11"]
    assert listed[0]["ext_seen_at"] >= first


async def test_a_version_that_is_not_a_version_is_not_stored(env):
    _, token = await pair_device(env, "Firefox (desktop)")

    for junk in ["", "   ", "not a version", "1" * 65, "../etc/passwd", "0.0.10 beta"]:
        assert (await report(env, token, junk)).status_code == 200, junk
        assert await browsers(env) == [], junk

    assert (await report(env, token, VERSION)).status_code == 200
    assert [row["ext_version"] for row in await browsers(env)] == [VERSION]


async def test_only_an_admin_reads_the_browser_list(env):
    _, token = await pair_device(env, "Firefox (desktop)")
    await report(env, token, VERSION)
    other = as_device(env, OTHER_TOKEN)
    assert (await other.get("/v1/admin/browsers")).status_code == 403
    assert (await other.get("/v1/me")).status_code == 200


def test_user_devices_prints_the_version_of_the_browser_that_reported_one(tmp_path, capsys):
    from utubot.auth import Auth
    from utubot.cli import main
    from utubot.config import load_config
    from utubot.db import Database

    config = tmp_path / "config.toml"
    config.write_text(
        f'[server]\ndata_dir = "{tmp_path}/d"\n[youtube]\noffline = true\n'
        '[[users]]\nname = "owner"\nadmin = true\n'
    )
    cfg = load_config(config)
    auth = Auth(cfg, Database(cfg.db_path))
    for name in ("Firefox (desktop)", "Living room TV"):
        code, _ = auth.create_pair_code("owner")
        auth.redeem(code, name, "127.0.0.1")

    device = next(row for row in auth.list_devices("owner") if row["device"] == "Firefox (desktop)")
    assert auth.record_extension_version(device["id"], VERSION)

    assert main(["--config", str(config), "user", "devices", "owner"]) == 0
    lines = capsys.readouterr().out.splitlines()
    browser = next(line for line in lines if "Firefox (desktop)" in line)
    tv = next(line for line in lines if "Living room TV" in line)
    assert f"ext {VERSION}" in browser
    assert "ext" not in tv
