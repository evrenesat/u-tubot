"""The phone's release feed: a signed phone build published into the app channel, and the versions the devices page shows."""

from __future__ import annotations

import json

import httpx
import pytest

from tests.test_voice_api import pair_device
from utubot import appchannel

APK = b"PK\x03\x04 a signed phone build"


@pytest.fixture
def app_dir(env, tmp_path):
    path = tmp_path / "app"
    path.mkdir(exist_ok=True)
    env.cfg.server.app_dir = str(path)
    return path


def publish(env, app_dir, version="0.3.7", code=3007, changelog="Wake word fixed"):
    apk = tmp_path_apk(app_dir, version)
    feed = appchannel.publish_phone(
        env.cfg, apk, version, code, [line for line in changelog.splitlines() if line]
    )
    return feed


def tmp_path_apk(app_dir, version: str):
    apk = app_dir.parent / appchannel.phone_apk_name(version)
    apk.write_bytes(APK)
    return apk


async def test_publishing_a_phone_build_writes_the_feed_the_phone_reads(env, app_dir):
    publish(env, app_dir)
    feed = json.loads((app_dir / "phone.json").read_text())
    assert feed["package"] == "dev.utubot.phone"
    assert feed["versionName"] == "0.3.7"
    assert feed["versionCode"] == 3007
    assert feed["file"] == "utubot-phone-0.3.7.apk"
    assert feed["sha256"] == appchannel._sha256(app_dir / "utubot-phone-0.3.7.apk")
    assert feed["size"] == len(APK)
    assert feed["changelog"] == ["Wake word fixed"]
    assert (app_dir / "utubot-phone-0.3.7.apk").read_bytes() == APK


async def test_the_published_feed_is_served_without_auth(env, app_dir):
    publish(env, app_dir)
    anon = httpx.AsyncClient(transport=env.client._transport, base_url="http://utubot")
    response = await anon.get("/app/phone.json")
    assert response.status_code == 200
    assert response.json()["versionName"] == "0.3.7"


def test_a_phone_build_is_refused_when_it_is_not_an_apk(env, app_dir):
    with pytest.raises(appchannel.PublishError, match="not an existing .apk"):
        appchannel.publish_phone(env.cfg, app_dir / "nope.apk", "0.3.7", 3007, [])
    with pytest.raises(appchannel.PublishError, match="positive integer"):
        appchannel.publish_phone(env.cfg, tmp_path_apk(app_dir, "0.3.7"), "0.3.7", 0, [])


async def test_the_devices_page_shows_the_newest_phone_build_and_what_each_device_runs(
    env, app_dir
):
    device_id, _token = await pair_device(env, "Phone")
    tv_id, _tv_token = await pair_device(env, "Den TV")
    env.svc.device_reports.save(
        "owner", device_id, "Phone", {"app": {"version": "0.3.6", "flavor": "phone"}}
    )
    env.svc.device_reports.save("owner", tv_id, "Den TV", {"app": {"version": "0.3.72"}})
    publish(env, app_dir, version="0.3.17", code=3017)
    body = (await env.client.get("/v1/me/devices")).json()
    assert body["phone"] == {"version_name": "0.3.17", "version_code": 3017}
    by_id = {device["id"]: device for device in body["devices"]}
    assert by_id[device_id]["app_version"] == "0.3.6"
    assert by_id[device_id]["app_flavor"] == "phone"
    assert by_id[tv_id]["app_version"] == "0.3.72"
    assert by_id[tv_id]["app_flavor"] == ""


async def test_without_a_published_build_the_page_says_so(env, app_dir):
    device_id, _token = await pair_device(env, "Phone")
    body = (await env.client.get("/v1/me/devices")).json()
    assert body["phone"] is None
    assert {device["id"]: device["app_version"] for device in body["devices"]}[device_id] == ""
    assert {device["id"]: device["app_flavor"] for device in body["devices"]}[device_id] == ""
