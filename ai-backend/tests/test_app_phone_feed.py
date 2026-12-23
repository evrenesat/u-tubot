from __future__ import annotations

import json

import httpx

VALID = {
    "package": "dev.utubot.phone",
    "versionCode": 11,
    "versionName": "0.3.8",
    "file": "utubot-phone-0.3.8.apk",
    "sha256": "ab" * 32,
    "size": 31316901,
}


def anon(env):
    return httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")


def publish(env, tmp_path, doc) -> None:
    app_dir = tmp_path / "app"
    app_dir.mkdir(exist_ok=True)
    env.cfg.server.app_dir = str(app_dir)
    text = doc if isinstance(doc, str) else json.dumps(doc)
    (app_dir / "phone.json").write_text(text, encoding="utf-8")


async def test_valid_feed_is_served_without_auth(env, tmp_path):
    publish(env, tmp_path, VALID)
    r = await anon(env).get("/app/phone.json")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/json")
    assert r.headers["cache-control"] == "no-cache"
    assert r.json() == VALID


async def test_missing_feed_is_404(env, tmp_path):
    env.cfg.server.app_dir = str(tmp_path / "empty")
    r = await anon(env).get("/app/phone.json")
    assert r.status_code == 404
    assert r.json() == {"error": "not found"}


async def test_malformed_feed_is_404(env, tmp_path):
    publish(env, tmp_path, "{not json")
    assert (await anon(env).get("/app/phone.json")).status_code == 404


async def test_wrong_package_is_404(env, tmp_path):
    publish(env, tmp_path, {**VALID, "package": "dev.example.other"})
    assert (await anon(env).get("/app/phone.json")).status_code == 404


async def test_invalid_fields_are_404(env, tmp_path):
    bad = [
        {**VALID, "versionCode": 0},
        {**VALID, "versionCode": "11"},
        {**VALID, "versionCode": True},
        {**VALID, "size": 0},
        {**VALID, "size": 1.5},
        {**VALID, "sha256": "ab" * 31},
        {**VALID, "sha256": "AB" * 32},
        {**VALID, "file": "../../tubeai.sqlite"},
        {**VALID, "file": "utubot-phone-0.3.8.apk/../../x"},
        {**VALID, "file": "/etc/passwd.apk"},
        {**VALID, "file": "x.apk\n"},
        {k: v for k, v in VALID.items() if k != "sha256"},
        ["not", "an", "object"],
    ]
    for doc in bad:
        publish(env, tmp_path, doc)
        r = await anon(env).get("/app/phone.json")
        assert r.status_code == 404, doc
        assert r.json() == {"error": "not found"}, doc


async def test_path_like_file_name_is_refused_even_if_apk_named(env, tmp_path):
    publish(env, tmp_path, {**VALID, "file": "sub/utubot-phone-0.3.8.apk"})
    assert (await anon(env).get("/app/phone.json")).status_code == 404
