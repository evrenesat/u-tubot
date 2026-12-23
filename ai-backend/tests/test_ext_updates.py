from __future__ import annotations

import json
from pathlib import Path
from urllib.parse import quote

import httpx

PACKAGE = "u-tubot-0.1.0.xpi"
MANIFEST = {
    "addons": {
        "u-tubot@utubot.example.com": {
            "version": "0.1.0",
            "update_link": "https://utubot.example.com/ext/u-tubot-0.1.0.xpi",
        }
    }
}


def anon(env):
    return httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")


def channel(env, tmp_path) -> Path:
    """Point the app at a fresh directory and hand back its `ext` one."""
    env.cfg.server.app_dir = str(tmp_path / "app")
    ext = tmp_path / "app" / "ext"
    ext.mkdir(parents=True, exist_ok=True)
    return ext


async def test_manifest_is_served_without_auth(env, tmp_path):
    ext = channel(env, tmp_path)
    (ext / "updates.json").write_text(json.dumps(MANIFEST), encoding="utf-8")
    res = await anon(env).get("/ext/updates.json")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/json")
    assert res.headers["cache-control"] == "no-cache"
    assert res.json() == MANIFEST


async def test_missing_manifest_is_404(env, tmp_path):
    channel(env, tmp_path)
    res = await anon(env).get("/ext/updates.json")
    assert res.status_code == 404
    assert res.json() == {"error": "no update published"}


async def test_package_is_served(env, tmp_path):
    ext = channel(env, tmp_path)
    (ext / PACKAGE).write_bytes(b"PK-fake-xpi")
    res = await anon(env).get(f"/ext/{PACKAGE}")
    assert res.status_code == 200
    assert res.headers["content-type"].startswith("application/x-xpinstall")
    assert res.content == b"PK-fake-xpi"


async def test_missing_package_is_404(env, tmp_path):
    channel(env, tmp_path)
    res = await anon(env).get("/ext/u-tubot-9.9.9.xpi")
    assert res.status_code == 404
    assert res.json() == {"error": "not found"}


async def test_only_the_release_name_shape_is_served(env, tmp_path):
    ext = channel(env, tmp_path)
    for name in (
        "u-tubot-0.1.xpi",
        "u-tubot-0.1.0.1.xpi",
        "u-tubot-0.1.0.zip",
        "u-tubot-0.1.0.xpi.apk",
        "u-tubot-0.1.0.xpi\n",
        "utubot-0.1.0.xpi",
        "u_tubot-0.1.0.xpi",
        "SHA256SUMS",
    ):
        (ext / name).write_bytes(b"PK-fake-xpi")
        res = await anon(env).get("/ext/" + quote(name))
        assert res.status_code == 404, name


async def test_no_path_outside_the_channel_directory(env, tmp_path):
    ext = channel(env, tmp_path)
    (ext / PACKAGE).write_bytes(b"PK-fake-xpi")
    (tmp_path / "app" / "updates.json").write_text("{}", encoding="utf-8")
    (tmp_path / "app" / "tubeai.sqlite").write_bytes(b"db")
    (tmp_path / "users.toml").write_text("[[users]]", encoding="utf-8")
    (ext / "sub").mkdir()
    (ext / "sub" / PACKAGE).write_bytes(b"PK-fake-xpi")
    a = anon(env)
    for path in (
        "/ext/updates.json",
        "/ext/..%2Fupdates.json",
        "/ext/%2e%2e%2Ftubeai.sqlite",
        "/ext/sub/u-tubot-0.1.0.xpi",
        "/ext/..%2F..%2Fusers.toml",
        "/ext/u-tubot-0.1.0.xpi%2F..%2F..%2Fusers.toml",
    ):
        assert (await a.get(path)).status_code == 404, path
    assert (await a.get("/app/updates.json")).status_code == 404


async def test_there_is_no_listing_and_no_upload_route(env, tmp_path):
    ext = channel(env, tmp_path)
    (ext / "updates.json").write_text("{}", encoding="utf-8")
    a = anon(env)
    for path in ("/ext", "/ext/", "/ext/SHA256SUMS"):
        assert (await a.get(path)).status_code == 404, path
    # nothing is published through the API: only the release tooling writes the two files
    for method in ("post", "put"):
        res = await getattr(a, method)("/ext/updates.json", json=MANIFEST)
        assert res.status_code == 405, (method, res.status_code)
    assert (await a.delete("/ext/updates.json")).status_code == 405
    for path in ("/ext/upload", "/ext/u-tubot-1.0.0.xpi"):
        assert (await a.post(path, json=MANIFEST)).status_code == 405, path
    assert (ext / "updates.json").read_text(encoding="utf-8") == "{}"
    assert not (ext / "upload").exists()


async def test_the_two_routes_set_no_cookie(env, tmp_path):
    ext = channel(env, tmp_path)
    (ext / "updates.json").write_text("{}", encoding="utf-8")
    (ext / PACKAGE).write_bytes(b"PK-fake-xpi")
    a = anon(env)
    for path in ("/ext/updates.json", f"/ext/{PACKAGE}"):
        res = await a.get(path)
        assert res.status_code == 200, path
        assert "set-cookie" not in res.headers, path


async def test_the_two_routes_are_rate_limited(env, tmp_path):
    ext = channel(env, tmp_path)
    (ext / "updates.json").write_text("{}", encoding="utf-8")
    (ext / PACKAGE).write_bytes(b"PK-fake-xpi")
    env.cfg.security.rate_per_ip_per_min = 2
    a = anon(env)
    for path in ("/ext/updates.json", f"/ext/{PACKAGE}"):
        env.svc.limiter._hits.clear()
        codes = [(await a.get(path)).status_code for _ in range(3)]
        assert codes == [200, 200, 429], path
        assert (await a.get(path)).headers["retry-after"]
