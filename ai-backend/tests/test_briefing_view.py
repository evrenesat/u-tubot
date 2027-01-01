"""The TV's briefing-by-id path: a paired TV mints a short view token (`POST /v1/device/briefings/{id}/view`),
the WebView opens `/b/{id}?token=`, and the template fetches the document and its pictures with the same token."""

from __future__ import annotations

import json
from pathlib import Path

from tests.conftest import OTHER_TOKEN, anon_client
from tests.test_voice_api import as_device, pair_device

FIXTURE = Path(__file__).resolve().parents[1] / "fixtures" / "briefing" / "demo.json"
ASSETS = Path(__file__).resolve().parents[1] / "fixtures" / "briefing" / "assets"


class Box:
    def __init__(self, t: float = 1000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t


def fixture_doc() -> dict:
    return json.loads(FIXTURE.read_text(encoding="utf-8"))


async def test_a_paired_tv_mints_a_view_token_and_opens_the_briefing_page(env):
    doc = env.svc.briefings.save("owner", fixture_doc())
    _device_id, token = await pair_device(env)
    tv = as_device(env, token)
    res = await tv.post(f"/v1/device/briefings/{doc['id']}/view")
    assert res.status_code == 200
    answer = res.json()
    assert answer["token"].startswith("utbv_")
    assert answer["expires_in_s"] == env.cfg.briefing.view_ttl_s
    assert answer["url"] == f"/b/{doc['id']}?token={answer['token']}"
    page = await anon_client(env).get(answer["url"])
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert "script-src 'self'" in page.headers["content-security-policy"]
    assert 'src="/ui/briefing/js/main.js"' in page.text
    assert answer["token"] not in page.text


async def test_the_view_token_loads_the_document_and_its_pictures(env):
    doc = env.svc.briefings.save("owner", fixture_doc())
    env.cfg.briefing.assets_dir = str(ASSETS)
    _device_id, token = await pair_device(env)
    tv = as_device(env, token)
    answer = (await tv.post(f"/v1/device/briefings/{doc['id']}/view")).json()
    view = answer["token"]
    anon = anon_client(env)
    got = await anon.get(f"/v1/me/briefings/{doc['id']}", params={"token": view})
    assert got.status_code == 200 and got.json()["id"] == doc["id"]
    picture = await anon.get(f"/v1/me/briefings/{doc['id']}/assets/cover-1", params={"token": view})
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/jpeg"
    assert picture.headers["cache-control"] == "no-store"
    missing = await anon.get(
        f"/v1/me/briefings/{doc['id']}/assets/no-such-asset", params={"token": view}
    )
    assert missing.status_code == 404


async def test_the_view_token_is_bound_to_the_briefing_and_expires(env):
    first = env.svc.briefings.save("owner", fixture_doc())
    other = dict(fixture_doc(), id="second-briefing")
    env.svc.briefings.save("owner", other)
    box = Box()
    env.svc.briefing_views.clock = box
    _device_id, token = await pair_device(env)
    tv = as_device(env, token)
    view = (await tv.post(f"/v1/device/briefings/{first['id']}/view")).json()["token"]
    anon = anon_client(env)
    assert (
        await anon.get(f"/v1/me/briefings/{other['id']}", params={"token": view})
    ).status_code == 401
    assert (await anon.get(f"/b/{other['id']}", params={"token": view})).status_code == 401
    box.t += env.cfg.briefing.view_ttl_s + 1
    assert (
        await anon.get(f"/v1/me/briefings/{first['id']}", params={"token": view})
    ).status_code == 401
    assert (await anon.get(f"/b/{first['id']}", params={"token": view})).status_code == 401


async def test_a_briefing_view_is_only_for_a_paired_tv_and_only_its_owners(env):
    doc = env.svc.briefings.save("owner", fixture_doc())
    # a config/user token (not a paired TV) is refused
    assert (await env.client.post(f"/v1/device/briefings/{doc['id']}/view")).status_code == 403
    # another user's paired TV cannot view the owner's briefing
    _other_device, other_token = await pair_device(env, "Other TV", user_token=OTHER_TOKEN)
    other_tv = as_device(env, other_token)
    assert (await other_tv.post(f"/v1/device/briefings/{doc['id']}/view")).status_code == 404
    # an unknown briefing is 404 and no token is minted
    _device_id, token = await pair_device(env)
    tv = as_device(env, token)
    assert (await tv.post("/v1/device/briefings/missing-one/view")).status_code == 404


async def test_the_page_and_the_document_refuse_a_missing_token(env):
    doc = env.svc.briefings.save("owner", fixture_doc())
    anon = anon_client(env)
    assert (await anon.get(f"/b/{doc['id']}")).status_code == 401
    assert (await anon.get(f"/b/{doc['id']}", params={"token": "utbv_wrong"})).status_code == 401
    assert (await anon.get(f"/v1/me/briefings/{doc['id']}")).status_code == 401
