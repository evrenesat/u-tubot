from __future__ import annotations

import gzip
import json

import httpx

from tests.conftest import OTHER_TOKEN
from tests.test_app_phone_feed import VALID as PHONE_FEED
from tests.test_voice_api import as_device, pair_device
from utubot import appsdevices
from utubot.auth import EXTENSION_VERSION_HEADER


def publish_channels(env, tmp_path, *, tv_version="0.3.4", tv_code=340, phone=None) -> None:
    app_dir = tmp_path / "app"
    app_dir.mkdir(exist_ok=True)
    env.cfg.server.app_dir = str(app_dir)
    (app_dir / "latest.json").write_text(
        json.dumps(
            {
                "version_name": tv_version,
                "version_code": tv_code,
                "changelog": ["New: films row", "Fixed: cut picker"],
                "files": {"universal": {"file": "u-tubot_0.3.4_universal.apk", "size": 9}},
            }
        )
    )
    if phone is not None:
        (app_dir / "phone.json").write_text(json.dumps(phone))


def report(version: str, flavor: str) -> dict:
    return {"app": {"version": version, "flavor": flavor}, "failures": []}


async def post_report(client, doc) -> None:
    resp = await client.post(
        "/v1/device/reports",
        content=gzip.compress(json.dumps(doc).encode()),
        headers={"Content-Encoding": "gzip"},
    )
    assert resp.status_code == 200


async def test_the_route_is_admin_only(env):
    other = httpx.AsyncClient(
        transport=env.client._transport,
        base_url="http://utubot",
        headers={"Authorization": f"Bearer {OTHER_TOKEN}"},
    )
    assert (await other.get("/v1/admin/apps")).status_code == 403
    assert (await env.client.get("/v1/admin/apps")).status_code == 200


async def test_channels_show_the_latest_published_versions_and_notes(env, tmp_path):
    publish_channels(
        env,
        tmp_path,
        phone={**PHONE_FEED, "versionCode": 11, "notes": "New: films row", "notes_title": "0.3.8"},
    )
    assert (await env.client.get("/app/phone.json")).status_code == 200
    body = (await env.client.get("/v1/admin/apps")).json()
    tv = body["channels"]["tv"]
    assert tv["published"] is True
    assert (tv["version_name"], tv["version_code"]) == ("0.3.4", 340)
    assert tv["notes"] == "New: films row\nFixed: cut picker"
    assert tv["published_at"] > 0
    phone = body["channels"]["phone"]
    assert phone["published"] is True
    assert (phone["version_name"], phone["version_code"]) == ("0.3.8", 11)
    assert phone["notes"] == "New: films row" and phone["notes_title"] == "0.3.8"
    assert phone["published_at"].endswith("Z")


async def test_a_malformed_tv_changelog_omits_the_notes_instead_of_failing(env, tmp_path):
    publish_channels(env, tmp_path)
    latest = tmp_path / "app" / "latest.json"
    manifest = json.loads(latest.read_text())
    manifest["changelog"] = ["New: films row", 7]
    latest.write_text(json.dumps(manifest))
    body = (await env.client.get("/v1/admin/apps")).json()
    tv = body["channels"]["tv"]
    assert tv["published"] is True and tv["notes"] == ""


async def test_no_channel_is_published_yet(env, tmp_path):
    env.cfg.server.app_dir = str(tmp_path / "none")
    body = (await env.client.get("/v1/admin/apps")).json()
    assert body["channels"]["tv"]["published"] is False
    assert body["channels"]["phone"]["published"] is False
    assert body["devices"] == []


async def test_a_tv_and_a_phone_are_listed_with_their_versions_and_badges(env, tmp_path):
    publish_channels(
        env,
        tmp_path,
        tv_version="0.3.4",
        tv_code=340,
        phone={**PHONE_FEED, "versionName": "0.3.9", "versionCode": 12},
    )
    tv_id, tv_token = await pair_device(env, "Den TV")
    phone_id, phone_token = await pair_device(env, "Pixel phone")
    await post_report(as_device(env, tv_token), report("0.3.2", "tv"))
    await post_report(as_device(env, phone_token), report("0.3.8", "phone"))
    rows = {r["name"]: r for r in (await env.client.get("/v1/admin/apps")).json()["devices"]}
    den = rows["Den TV"]
    assert (den["kind"], den["installed"], den["channel_version"], den["status"]) == (
        "TV",
        "0.3.2",
        "0.3.4",
        "update available",
    )
    assert den["last_seen"] > 0 and den["id"] == tv_id
    pixel = rows["Pixel phone"]
    assert (pixel["kind"], pixel["installed"], pixel["channel_version"], pixel["status"]) == (
        "phone",
        "0.3.8",
        "0.3.9",
        "update available",
    )
    assert pixel["id"] == phone_id


async def test_up_to_date_and_the_order_puts_updates_first(env, tmp_path):
    publish_channels(env, tmp_path, tv_version="0.3.4", tv_code=340)
    _, old_token = await pair_device(env, "Old TV")
    _, new_token = await pair_device(env, "New TV")
    await post_report(as_device(env, old_token), report("0.3.1", "tv"))
    await post_report(as_device(env, new_token), report("0.3.4", "tv"))
    devices = (await env.client.get("/v1/admin/apps")).json()["devices"]
    assert [d["name"] for d in devices] == ["Old TV", "New TV"]
    assert devices[1]["status"] == "up to date"


async def test_a_device_that_never_reported_is_listed_without_a_version(env, tmp_path):
    publish_channels(env, tmp_path)
    await pair_device(env, "Quiet device")
    row = (await env.client.get("/v1/admin/apps")).json()["devices"][0]
    assert row["name"] == "Quiet device" and row["kind"] == "device"
    assert row["installed"] == "" and row["status"] == "" and row["last_seen"] is None


async def test_a_phone_that_never_reported_is_listed_with_an_unknown_version(env, tmp_path):
    publish_channels(
        env,
        tmp_path,
        tv_version="0.3.4",
        tv_code=340,
        phone={**PHONE_FEED, "versionName": "0.3.9", "versionCode": 12},
    )
    _, tv_token = await pair_device(env, "Den TV")
    await post_report(as_device(env, tv_token), report("0.3.4", "tv"))
    await pair_device(env, "Pixel phone")
    rows = {r["name"]: r for r in (await env.client.get("/v1/admin/apps")).json()["devices"]}
    pixel = rows["Pixel phone"]
    assert (pixel["kind"], pixel["installed"], pixel["channel_version"], pixel["status"]) == (
        "phone",
        "",
        "0.3.9",
        "unknown",
    )
    assert rows["Den TV"]["status"] == "up to date"


async def test_a_tv_that_never_told_its_version_reads_unknown(env, tmp_path):
    publish_channels(env, tmp_path)
    _, token = await pair_device(env, "Silent TV")
    await post_report(as_device(env, token), {"failures": []})
    row = (await env.client.get("/v1/admin/apps")).json()["devices"][0]
    assert row["kind"] == "TV" and row["installed"] == "" and row["status"] == "unknown"


async def test_the_settings_sync_version_counts_as_the_installed_one(env, tmp_path):
    env.cfg.settings_sync.enabled = True
    publish_channels(env, tmp_path, tv_version="0.3.4", tv_code=340)
    _, token = await pair_device(env, "Den TV")
    tv = as_device(env, token)
    resp = await tv.post("/v1/device/settings", json={"app_version": "0.3.4", "applied_version": 0})
    assert resp.status_code in (200, 204)
    row = (await env.client.get("/v1/admin/apps")).json()["devices"][0]
    assert row["installed"] == "0.3.4" and row["status"] == "up to date" and row["kind"] == "TV"


async def test_a_newer_report_overrides_an_older_settings_version(env, tmp_path):
    env.cfg.settings_sync.enabled = True
    publish_channels(env, tmp_path, tv_version="0.3.4", tv_code=340)
    _, token = await pair_device(env, "Den TV")
    tv = as_device(env, token)
    await tv.post("/v1/device/settings", json={"app_version": "0.3.1", "applied_version": 0})
    await post_report(tv, report("0.3.4", "tv"))
    row = (await env.client.get("/v1/admin/apps")).json()["devices"][0]
    assert row["installed"] == "0.3.4" and row["status"] == "up to date"


def test_version_compare_orders_numbers_and_ignores_build_suffixes():
    assert appsdevices.compare("0.3.10", "0.3.9") == 1
    assert appsdevices.compare("0.3.2", "0.3.4") == -1
    assert appsdevices.compare("0.3.202611261715+b2c3d4e", "0.3.4") == 1
    assert appsdevices.compare("0.9.14-debug", "0.9.14") == 0
    assert appsdevices.compare("", "0.3.4") == 0
    assert appsdevices.compare("0.3.2", "") == 0


def publish_extension(env, tmp_path, version: str) -> None:
    ext = tmp_path / "app" / "ext"
    ext.mkdir(parents=True, exist_ok=True)
    env.cfg.server.app_dir = str(tmp_path / "app")
    (ext / "updates.json").write_text(
        json.dumps(
            {
                "addons": {
                    "u-tubot@utubot.example.com": {
                        "updates": [
                            {
                                "version": version,
                                "update_link": "https://utubot.example.com/ext/u-tubot-"
                                + version
                                + ".xpi",
                                "update_hash": "sha256:" + "0" * 64,
                            }
                        ]
                    }
                }
            }
        )
    )


async def report_extension(client, version: str) -> None:
    resp = await client.get("/v1/me", headers={EXTENSION_VERSION_HEADER: version})
    assert resp.status_code == 200


async def test_extension_channel_and_extension_device_are_listed_and_compared(env, tmp_path):
    publish_extension(env, tmp_path, "0.0.12")
    _, old_token = await pair_device(env, "Firefox (old)")
    _, new_token = await pair_device(env, "Firefox (new)")
    await report_extension(as_device(env, old_token), "0.0.10")
    await report_extension(as_device(env, new_token), "0.0.12")
    body = (await env.client.get("/v1/admin/apps")).json()
    ext_channel = body["channels"]["extension"]
    assert ext_channel["published"] is True and ext_channel["version_name"] == "0.0.12"
    assert ext_channel["version_code"] is None and ext_channel["published_at"] > 0
    rows = {r["name"]: r for r in body["devices"]}
    old = rows["Firefox (old)"]
    assert (old["kind"], old["installed"], old["channel_version"], old["status"]) == (
        "extension",
        "0.0.10",
        "0.0.12",
        "update available",
    )
    assert old["last_seen"] > 0
    new = rows["Firefox (new)"]
    assert (new["kind"], new["installed"], new["status"]) == ("extension", "0.0.12", "up to date")


async def test_an_extension_with_no_published_channel_gets_no_badge(env, tmp_path):
    env.cfg.server.app_dir = str(tmp_path / "none")
    _, token = await pair_device(env, "Firefox")
    await report_extension(as_device(env, token), "0.0.10")
    row = (await env.client.get("/v1/admin/apps")).json()["devices"][0]
    assert (row["kind"], row["installed"], row["channel_version"], row["status"]) == (
        "extension",
        "0.0.10",
        "",
        "",
    )


async def test_a_later_report_without_an_app_version_does_not_clear_the_installed_one(
    env, tmp_path
):
    publish_channels(env, tmp_path, tv_version="0.3.4", tv_code=340)
    _, token = await pair_device(env, "Den TV")
    tv = as_device(env, token)
    await post_report(tv, report("0.3.4", "tv"))
    await post_report(tv, {"failures": []})
    row = (await env.client.get("/v1/admin/apps")).json()["devices"][0]
    assert row["kind"] == "TV" and row["installed"] == "0.3.4" and row["status"] == "up to date"


async def test_a_reported_version_with_no_published_channel_gets_no_badge(env, tmp_path):
    env.cfg.server.app_dir = str(tmp_path / "none")
    _, token = await pair_device(env, "Den TV")
    await post_report(as_device(env, token), report("0.3.4", "tv"))
    row = (await env.client.get("/v1/admin/apps")).json()["devices"][0]
    assert (row["kind"], row["installed"], row["channel_version"], row["status"]) == (
        "TV",
        "0.3.4",
        "",
        "",
    )


async def test_a_phone_feed_without_a_version_name_does_not_break_the_admin_apps(env, tmp_path):
    bad = {k: v for k, v in PHONE_FEED.items() if k != "versionName"}
    publish_channels(env, tmp_path, phone=bad)
    assert (await env.client.get("/app/phone.json")).status_code == 404
    assert (await env.client.get("/app/phone-changelog.json")).json() == {"entries": []}
    body = (await env.client.get("/v1/admin/apps")).json()
    assert body["channels"]["phone"]["published"] is False
    assert body["channels"]["tv"]["published"] is True


async def test_a_legacy_changelog_feed_becomes_the_phone_changelog_notes(env, tmp_path):
    publish_channels(
        env,
        tmp_path,
        phone={**PHONE_FEED, "changelog": ["New: films row", "Fixed: cut picker"]},
    )
    assert (await env.client.get("/app/phone.json")).status_code == 200
    body = (await env.client.get("/v1/admin/apps")).json()
    assert body["channels"]["phone"]["notes"] == "New: films row\nFixed: cut picker"
    entries = (await env.client.get("/app/phone-changelog.json")).json()["entries"]
    assert entries[0]["notes"] == "New: films row\nFixed: cut picker"
