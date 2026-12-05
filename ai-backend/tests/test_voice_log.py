"""The phone's voice log: stored per device (the last five), size-capped, read by the owner as plain text."""

from __future__ import annotations

from tests.test_voice_api import TOKEN, anon_client, as_device, pair_device
from utubot.voicelogs import KEEP_PER_DEVICE, MAX_BODY_BYTES, VoiceLogs

LOG = "12:00:00 I UtubotVoice: recording end reason=user ms=1200 -> sending\n"


async def phone(env, name="Pixel"):
    device_id, token = await pair_device(env, name)
    return device_id, as_device(env, token)


async def test_a_phone_posts_its_log_and_the_owner_reads_it_latest_first(env):
    device_id, client = await phone(env)
    resp = await client.post(
        "/v1/me/voice-log",
        content=(LOG + "first").encode(),
        headers={"x-utubot-app-version": "0.3.80"},
    )
    assert resp.status_code == 200 and resp.json()["id"]
    await client.post("/v1/me/voice-log", content=(LOG + "second").encode())
    read = await env.client.get(
        f"/v1/me/voice-log?device={device_id}", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert read.status_code == 200
    assert read.headers["content-type"].startswith("text/plain")
    text = read.text
    assert text.index("second") < text.index("first")
    assert "app 0.3.80" in text and "app unknown" in text


async def test_only_the_last_five_logs_per_device_are_kept(env):
    device_id, client = await phone(env)
    for i in range(KEEP_PER_DEVICE + 3):
        await client.post("/v1/me/voice-log", content=f"log-{i}".encode())
    kept = env.svc.voice_logs.latest("owner", device_id)
    assert len(kept) == KEEP_PER_DEVICE
    bodies = [bytes(k["body"]).decode() for k in kept]
    assert bodies == [f"log-{i}" for i in range(KEEP_PER_DEVICE + 2, 2, -1)]


async def test_pruning_is_per_device(env):
    first, first_client = await phone(env, "Pixel")
    second, second_client = await phone(env, "Spare")
    await second_client.post("/v1/me/voice-log", content=b"spare")
    for i in range(KEEP_PER_DEVICE + 1):
        await first_client.post("/v1/me/voice-log", content=f"p{i}".encode())
    assert len(env.svc.voice_logs.latest("owner", second)) == 1
    assert len(env.svc.voice_logs.latest("owner", first)) == KEEP_PER_DEVICE


async def test_a_body_past_the_cap_is_refused_with_413_and_not_stored(env):
    device_id, client = await phone(env)
    resp = await client.post("/v1/me/voice-log", content=b"x" * (MAX_BODY_BYTES + 1))
    assert resp.status_code == 413
    assert env.svc.voice_logs.latest("owner", device_id) == []
    ok = await client.post("/v1/me/voice-log", content=b"x" * MAX_BODY_BYTES)
    assert ok.status_code == 200


async def test_a_config_token_or_browser_is_not_a_phone(env):
    assert (await env.client.post("/v1/me/voice-log", content=LOG.encode())).status_code == 400
    assert (
        await anon_client(env).post("/v1/me/voice-log", content=LOG.encode())
    ).status_code == 401


async def test_the_read_is_limited_to_the_owner_of_the_phone(env):
    device_id, client = await phone(env)
    await client.post("/v1/me/voice-log", content=LOG.encode())
    env.svc.voice_logs.save("someone", "other-device", "", b"theirs")
    assert (await client.get(f"/v1/me/voice-log?device={device_id}")).status_code == 403
    own = await env.client.get(
        f"/v1/me/voice-log?device={device_id}", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert "UtubotVoice" in own.text and "theirs" not in own.text
    assert env.svc.voice_logs.latest("someone", device_id) == []
    missing = await env.client.get(
        "/v1/me/voice-log?device=other-device", headers={"Authorization": f"Bearer {TOKEN}"}
    )
    assert missing.status_code == 404
    assert (await env.client.get("/v1/me/voice-log")).status_code == 400
    assert (await anon_client(env).get(f"/v1/me/voice-log?device={device_id}")).status_code == 401


async def test_a_paired_phone_cannot_read_its_own_or_another_phones_log(env):
    first, first_client = await phone(env, "Pixel")
    second, _ = await phone(env, "Spare")
    await first_client.post("/v1/me/voice-log", content=LOG.encode())
    assert (await first_client.get(f"/v1/me/voice-log?device={first}")).status_code == 403
    assert (await first_client.get(f"/v1/me/voice-log?device={second}")).status_code == 403


async def test_revoking_a_phone_deletes_its_logs(env):
    device_id, client = await phone(env)
    await client.post("/v1/me/voice-log", content=LOG.encode())
    await client.post("/v1/me/voice-log", content=LOG.encode())
    assert len(env.svc.voice_logs.latest("owner", device_id)) == 2
    assert env.svc.auth.revoke(device_id, "owner")
    assert env.svc.voice_logs.latest("owner", device_id) == []
    rows = env.svc.db.all("SELECT id FROM device_voice_logs WHERE device_id=?", [device_id])
    assert rows == []


def test_the_store_keeps_the_newest_five_and_stamps_the_time(env):
    now = [1_700_000_000.0]
    store = VoiceLogs(env.svc.db, clock=lambda: now[0])
    for i in range(7):
        now[0] += 1
        store.save("owner", "d9", "0.1", f"entry {i}".encode())
    rows = store.latest("owner", "d9")
    assert [r["received_ms"] for r in rows] == [
        1_700_000_007_000,
        1_700_000_006_000,
        1_700_000_005_000,
        1_700_000_004_000,
        1_700_000_003_000,
    ]
