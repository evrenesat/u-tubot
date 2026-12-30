from __future__ import annotations

import json

import httpx


def anon(env) -> httpx.AsyncClient:
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=env.app), base_url="http://utubot")


async def test_updates_json_is_public_json_with_no_cache(env, tmp_path):
    ext = tmp_path / "app" / "ext"
    ext.mkdir(parents=True)
    doc = {
        "addons": {
            "u-tubot@utubot.example.com": {
                "update_link": "https://utubot.example.com/ext/updates.json"
            }
        }
    }
    (ext / "updates.json").write_text(json.dumps(doc))
    env.cfg.server.app_dir = str(tmp_path / "app")
    r = await anon(env).get("/ext/updates.json")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.headers["cache-control"] == "no-cache"
    assert r.json() == doc
    assert "set-cookie" not in r.headers


async def test_updates_json_missing_is_404(env, tmp_path):
    env.cfg.server.app_dir = str(tmp_path / "app")
    r = await anon(env).get("/ext/updates.json")
    assert r.status_code == 404
    assert r.json() == {"error": "no update published"}


async def test_xpi_is_served_when_name_matches_and_file_exists(env, tmp_path):
    ext = tmp_path / "app" / "ext"
    ext.mkdir(parents=True)
    (ext / "u-tubot-1.2.3.xpi").write_bytes(b"xpi-bytes")
    env.cfg.server.app_dir = str(tmp_path / "app")
    r = await anon(env).get("/ext/u-tubot-1.2.3.xpi")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/x-xpinstall")
    assert r.content == b"xpi-bytes"
    assert "set-cookie" not in r.headers


async def test_a_head_request_answers_with_the_headers_only(env, tmp_path):
    ext = tmp_path / "app" / "ext"
    ext.mkdir(parents=True)
    (ext / "u-tubot-1.2.3.xpi").write_bytes(b"xpi-bytes")
    (ext / "updates.json").write_text("{}")
    env.cfg.server.app_dir = str(tmp_path / "app")
    r = await anon(env).head("/ext/u-tubot-1.2.3.xpi")
    assert (r.status_code, r.content) == (200, b"")
    assert r.headers["content-type"].startswith("application/x-xpinstall")
    assert r.headers["content-length"] == str(len(b"xpi-bytes"))
    assert (await anon(env).head("/ext/updates.json")).status_code == 200
    assert (await anon(env).head("/ext/u-tubot-9.9.9.xpi")).status_code == 404


async def test_xpi_missing_file_is_404(env, tmp_path):
    (tmp_path / "app" / "ext").mkdir(parents=True)
    env.cfg.server.app_dir = str(tmp_path / "app")
    assert (await anon(env).get("/ext/u-tubot-1.2.3.xpi")).status_code == 404


async def test_names_outside_the_pattern_are_404(env, tmp_path):
    ext = tmp_path / "app" / "ext"
    ext.mkdir(parents=True)
    (ext / "updates.json").write_text("{}")
    (ext / "u-tubot-1.2.3.xpi").write_bytes(b"x")
    (ext / "evil.xpi").write_bytes(b"x")
    (ext / "u-tubot-x.y.z.xpi").write_bytes(b"x")
    (ext / "u-tubot-1.2.xpi").write_bytes(b"x")
    (tmp_path / "app" / "evil.xpi").write_bytes(b"x")
    env.cfg.server.app_dir = str(tmp_path / "app")
    a = anon(env)
    for name in (
        "evil.xpi",
        "u-tubot-x.y.z.xpi",
        "u-tubot-1.2.xpi",
        "..%2F..%2Fevil.xpi",
    ):
        assert (await a.get(f"/ext/{name}")).status_code == 404


async def test_ext_routes_are_rate_limited_per_ip(env, tmp_path):
    (tmp_path / "app" / "ext").mkdir(parents=True)
    (tmp_path / "app" / "ext" / "updates.json").write_text("{}")
    env.cfg.server.app_dir = str(tmp_path / "app")
    env.cfg.security.rate_per_ip_per_min = 3
    a = anon(env)
    assert (await a.get("/ext/updates.json")).status_code == 200
    assert (await a.get("/ext/updates.json")).status_code == 200
    assert (await a.get("/ext/updates.json")).status_code == 200
    assert (await a.get("/ext/updates.json")).status_code == 429
