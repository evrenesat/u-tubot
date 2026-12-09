"""Crash reports and player logs a TV uploads: stored per user and device, kept for a while, read from the CLI."""

from __future__ import annotations

import gzip
import json
import os

import pytest

from tests.test_voice_api import as_device, pair_device
from utubot.cli import main
from utubot import intentgate
from utubot.devicereports import DeviceReports, ReportRefused, unpack
from utubot.intentgate import ACCIDENTAL, Verdict

REPORT = {
    "app": {"version": "0.3.72"},
    "failures": [{"kind": "crash", "error": "NPE"}, {"kind": "anr"}, {"kind": "error"}],
    "events": ["12:00:00 open stream"],
}


def packed(doc) -> bytes:
    return gzip.compress(json.dumps(doc).encode())


async def tv(env, name="Den TV"):
    device_id, token = await pair_device(env, name)
    return device_id, as_device(env, token)


async def test_a_tv_uploads_gzip_and_the_server_stores_it_per_device(env):
    device_id, client = await tv(env)
    resp = await client.post(
        "/v1/device/reports", content=packed(REPORT), headers={"Content-Encoding": "gzip"}
    )
    assert resp.status_code == 200
    stored = env.svc.device_reports.get(int(resp.json()["id"]))
    assert stored["device_id"] == device_id and stored["device_name"] == "Den TV"
    assert (stored["crashes"], stored["anrs"], stored["errors"]) == (1, 1, 1)
    assert stored["app_version"] == "0.3.72"
    assert stored["report"]["events"] == REPORT["events"]


async def test_plain_json_works_and_a_config_token_is_not_a_device(env):
    _, client = await tv(env)
    assert (await client.post("/v1/device/reports", json=REPORT)).status_code == 200
    assert (await env.client.post("/v1/device/reports", json=REPORT)).status_code == 400
    assert (await env.client.post("/v1/device/reports", json=REPORT)).status_code != 401


async def test_bad_bodies_are_refused(env):
    _, client = await tv(env)
    gz = {"Content-Encoding": "gzip"}
    assert (await client.post("/v1/device/reports", content=b"nope", headers=gz)).status_code == 400
    assert (await client.post("/v1/device/reports", content=b"[1]")).status_code == 400
    assert (await client.post("/v1/device/reports", content=b"{")).status_code == 400
    env.cfg.reports.max_report_bytes = 2048
    big = {"events": ["x" * 5000]}
    assert (await client.post("/v1/device/reports", json=big)).status_code == 413
    bomb = gzip.compress(json.dumps({"events": ["x" * 50000]}).encode())
    assert len(bomb) < 2048
    assert (await client.post("/v1/device/reports", content=bomb, headers=gz)).status_code == 413


async def test_unauthenticated_uploads_are_refused(env):
    from tests.test_voice_api import anon_client

    assert (await anon_client(env).post("/v1/device/reports", json=REPORT)).status_code == 401


def test_unpack_limits():
    with pytest.raises(ReportRefused):
        unpack(b"x" * 10, False, 5)


def test_retention_by_age_and_size(env):
    store: DeviceReports = env.svc.device_reports
    now = [1_000_000.0]
    store.clock = lambda: now[0]
    store.cfg.keep_days = 30
    old = store.save("owner", "d1", "TV", REPORT)
    now[0] += 31 * 86400
    fresh = store.save("owner", "d1", "TV", REPORT)
    assert store.get(old) is None and store.get(fresh) is not None
    store.cfg.max_bytes_per_user = 1500
    ids = [store.save("owner", "d1", "TV", {"events": [os.urandom(300).hex()]}) for i in range(8)]
    kept = [r["id"] for r in store.list("owner")]
    assert ids[-1] in kept and ids[0] not in kept


def test_counts_cover_a_week_and_one_user(env):
    store: DeviceReports = env.svc.device_reports
    store.save("owner", "d1", "TV", REPORT)
    store.save("someone", "d2", "TV", REPORT)
    assert store.counts()["crashes"] == 2
    assert store.counts("owner") == {"days": 7, "reports": 1, "crashes": 1, "anrs": 1}


async def test_status_has_the_counts(env):
    _, client = await tv(env)
    await client.post("/v1/device/reports", json=REPORT)
    status = (await env.client.get("/v1/status")).json()
    assert status["reports"]["crashes"] == 1


def test_cli_list_and_show(env, tmp_path, capsys):
    env.svc.device_reports.save("owner", "d1", "Den TV", REPORT)
    config = tmp_path / "config.toml"
    config.write_text(f'[server]\ndata_dir = "{env.cfg.server.data_dir}"\n')
    assert main(["--config", str(config), "reports", "list"]) == 0
    assert "Den TV" in capsys.readouterr().out
    first = env.svc.device_reports.list()[0]["id"]
    assert main(["--config", str(config), "reports", "show", str(first)]) == 0
    assert json.loads(capsys.readouterr().out)["report"]["events"] == REPORT["events"]
    assert main(["--config", str(config), "reports", "show", "9999"]) == 1


WAKE_REPORT = {
    "app": {"version": "0.3.80"},
    "wake": {
        "events": [
            {"at_ms": 1000, "score": 0.91, "voiced_ms": 1800, "rec_s": 3, "outcome": "sent"},
            {"at_ms": 2000, "score": 0.62, "voiced_ms": 0, "rec_s": 30, "outcome": "no_speech"},
            {"at_ms": 3000, "score": 0.7, "voiced_ms": 400, "rec_s": 5, "outcome": "cancelled"},
        ]
    },
}


async def test_wake_events_are_stored_with_the_report_and_summarised(env):
    _, client = await tv(env)
    assert (await client.post("/v1/device/reports", json=WAKE_REPORT)).status_code == 200
    doc = (await env.client.get("/v1/admin/wake")).json()
    assert doc["triggers"] == 3
    assert doc["outcomes"] == {"sent": 1, "no_speech": 1, "cancelled": 1}
    assert doc["sent_share"] == 0.333
    assert [e["outcome"] for e in doc["events"]] == ["cancelled", "no_speech", "sent"]
    assert doc["events"][2]["voiced_ms"] == 1800 and doc["events"][2]["rec_s"] == 3
    assert doc["events"][2]["device_name"] == "Den TV"


async def test_the_false_accept_share_counts_tv_audio_holds_and_cancels(env):
    _, client = await tv(env)
    assert (await client.post("/v1/device/reports", json=WAKE_REPORT)).status_code == 200
    env.svc.intent.record(Verdict(ACCIDENTAL, intentgate.R_TV_AUDIO), "where is the boat", "voice")
    doc = (await env.client.get("/v1/admin/wake")).json()
    assert doc["tv_audio_held"] == 1
    assert doc["false_accept_share"] == 0.667


async def test_the_newest_event_comes_first_within_a_report(env):
    _, client = await tv(env)
    report = {"wake": {"events": [{"at_ms": i, "outcome": "sent"} for i in range(1, 4)]}}
    assert (await client.post("/v1/device/reports", json=report)).status_code == 200
    doc = (await env.client.get("/v1/admin/wake")).json()
    assert [e["at_ms"] for e in doc["events"]] == [3, 2, 1]


async def test_a_report_without_wake_events_adds_nothing(env):
    _, client = await tv(env)
    assert (await client.post("/v1/device/reports", json=REPORT)).status_code == 200
    doc = (await env.client.get("/v1/admin/wake")).json()
    assert doc == {
        "days": 7,
        "triggers": 0,
        "outcomes": {},
        "sent_share": None,
        "events": [],
        "tv_audio_held": 0,
        "false_accept_share": None,
    }


async def test_the_wake_list_is_capped_but_the_counts_are_not(env):
    _, client = await tv(env)
    many = {"wake": {"events": [{"at_ms": i, "outcome": "sent"} for i in range(30)]}}
    assert (await client.post("/v1/device/reports", json=many)).status_code == 200
    doc = (await env.client.get("/v1/admin/wake?limit=10")).json()
    assert doc["triggers"] == 30 and len(doc["events"]) == 10
