from __future__ import annotations

import time

import pytest

from tests.synth_video import ffmpeg_available, make_video
from utubot.config import LLMTask
from utubot.db import Database
from utubot.feature import (
    FeatureStore,
    FeatureUsage,
    cost_for,
    feature_run,
    median_p90,
    run_accumulate,
)
from utubot.watch import watched_deps_installed

VID = "abcdefghijk"
# the config default model for these features is "worker"; a distinct alias proves a switch moved.
NEW_ALIAS = "smart"


async def test_admin_features_page_lists_features_and_aliases(env):
    r = await env.client.get("/v1/admin/features")
    assert r.status_code == 200
    body = r.json()
    features = {f["feature"]: f for f in body["features"]}
    # triage, summary, answer, analysis and captions are configured by default; glance/cuts are not.
    for f in ("summary", "answer", "triage", "analysis", "captions"):
        assert f in features
    assert "glance" not in features and "cuts" not in features
    # the default alias is the config model, not yet overridden, with an empty audit trail
    assert features["analysis"]["alias"] == "worker"
    assert features["analysis"]["overridden"] is False
    assert features["analysis"]["changes"] == []
    assert features["analysis"]["usage"]["calls"] == 0
    # the switch is validated against the mock's models plus the known config aliases
    assert set(body["aliases"]) >= {"fast", "worker", "smart", "llama3.1:8b"}


async def test_cuts_director_feature_is_listed_only_when_configured(env):
    r = await env.client.get("/v1/admin/features")
    features = {f["feature"] for f in r.json()["features"]}
    assert "cuts_director" not in features

    env.cfg.llm.cuts_director = LLMTask(model="directormodel")
    r = await env.client.get("/v1/admin/features")
    features = {f["feature"]: f for f in r.json()["features"]}
    assert "cuts_director" in features
    assert features["cuts_director"]["alias"] == "directormodel"
    assert features["cuts_director"]["overridden"] is False

    r = await env.client.put("/v1/admin/features/cuts_director", json={"alias": NEW_ALIAS})
    assert r.status_code == 200
    payload = r.json()
    assert payload["alias"] == NEW_ALIAS and payload["overridden"] is True

    r = await env.client.delete("/v1/admin/features/cuts_director")
    assert r.status_code == 200
    payload = r.json()
    assert payload["alias"] == "directormodel" and payload["overridden"] is False


async def test_set_alias_routes_the_next_call(env):
    # point the analysis feature (served by the insight endpoint) away from its default
    r = await env.client.put("/v1/admin/features/analysis", json={"alias": NEW_ALIAS})
    assert r.status_code == 200
    payload = r.json()
    assert payload["alias"] == NEW_ALIAS and payload["overridden"] is True
    # the choice is effective on the very next call, with no restart
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert NEW_ALIAS in [c["model"] for c in env.llm.calls]
    # and the change is logged for the admin audit trail
    assert payload["changes"][0]["to"] == NEW_ALIAS and payload["changes"][0]["by"] == "owner"


async def test_unknown_alias_is_refused_and_not_applied(env):
    r = await env.client.put("/v1/admin/features/analysis", json={"alias": "not-a-model"})
    assert r.status_code == 400
    # nothing was applied: the feature still runs on its config default
    assert env.svc.llm.features.override_for("analysis") is None
    row = next(
        f
        for f in (await env.client.get("/v1/admin/features")).json()["features"]
        if f["feature"] == "analysis"
    )
    assert row["alias"] == "worker" and row["overridden"] is False


async def test_set_empty_alias_is_refused(env):
    r = await env.client.put("/v1/admin/features/analysis", json={"alias": "   "})
    assert r.status_code == 400


async def test_unknown_feature_is_refused(env):
    r = await env.client.put("/v1/admin/features/glance", json={"alias": "worker"})
    assert r.status_code == 400
    r = await env.client.delete("/v1/admin/features/glance")
    assert r.status_code == 400


async def test_reset_returns_to_config_default(env):
    await env.client.put("/v1/admin/features/analysis", json={"alias": NEW_ALIAS})
    r = await env.client.delete("/v1/admin/features/analysis")
    assert r.status_code == 200
    assert r.json()["alias"] == "worker" and r.json()["overridden"] is False
    # a second reset has nothing to drop
    r = await env.client.delete("/v1/admin/features/analysis")
    assert r.status_code == 404


async def test_response_carries_cost_and_elapsed(env):
    r = await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    assert r.status_code == 200
    body = r.json()
    assert body["status"] == "ready" and body["key_points"] == ["a", "b"]
    assert "cost_usd" in body and "elapsed_s" in body
    assert isinstance(body["cost_usd"], (int, float))
    assert body["elapsed_s"] >= 0.0


async def test_cost_is_recorded_in_feature_calls(env):
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    rows = env.svc.db.all("SELECT feature, alias FROM feature_calls WHERE feature=?", ["analysis"])
    assert rows, "the insight call should record its alias in feature_calls"
    assert rows[0]["alias"] == "worker"


async def test_cost_is_unknown_without_a_price(env):
    # no per-alias price is configured, so the cost is reported as unknown rather than guessed
    assert env.cfg.usage.price_usd_per_million == {}
    await env.client.get(f"/v1/videos/{VID}/insight", params={"wait_ms": 5000})
    row = env.svc.db.one(
        "SELECT cost FROM feature_calls WHERE feature=? AND alias=?",
        ["analysis", "worker"],
    )
    assert row["cost"] is None


def _set_cut_transcript(fetcher, *, n: int = 12, seconds_each: float = 5.0):
    segs = []
    at = 0.0
    for i in range(n):
        segs.append((at, at + seconds_each / 2, f"Fragment {i} first part"))
        segs.append((at + seconds_each / 2, at + seconds_each, f"Fragment {i} second part {i}."))
        at += seconds_each
    fetcher.segments = segs
    fetcher.meta_extra = {"duration_s": int(at)}
    return segs


async def _wait_ready(env, request_id: str):
    deadline = time.monotonic() + 120
    while True:
        r = await env.client.get(f"/v1/cuts/{request_id}", params={"wait_ms": 5000})
        doc = r.json()
        if doc.get("state") in ("ready", "failed") or time.monotonic() > deadline:
            return doc


@pytest.mark.skipif(
    not watched_deps_installed() or not ffmpeg_available(),
    reason="ffmpeg and Pillow are required",
)
async def test_quick_and_watched_cuts_record_one_feature_call_per_model_call(
    env, monkeypatch, tmp_path
):
    # Tasks built directly (not through config validation) carry no feature tag; cuts must still
    # attribute every model call to its feature, alias, tokens, time and cost.
    env.cfg.llm.cuts = LLMTask(model="cutmodel")
    env.cfg.llm.cuts_vision = LLMTask(model="visionmodel")
    env.cfg.usage.price_usd_per_million = {"cutmodel": 2.0, "visionmodel": 3.0}
    env.cfg.cuts.poll_s = 0.02
    env.cfg.cuts.transcript_wait_s = 60.0
    env.cfg.cuts.wait_ms_cap = 3000
    env.cfg.cuts.default_wait_ms = 0
    env.cfg.captions.job_poll_s = 0.02
    env.cfg.cuts.watched.describe_timeout_s = 20.0
    monkeypatch.setattr(env.svc.llm, "_count", lambda resp: (120, 30))
    cut_answer = {
        "parts": [{"from": 1, "to": 4, "label": "The demo"}],
        "summary": "The demo.",
        "kept_s": 20,
    }
    _set_cut_transcript(env.fetcher)

    env.llm.cut_answer = cut_answer
    r = await env.client.post(
        f"/v1/videos/{VID}/cuts", json={"preset": "cut-demo", "mode": "quick"}
    )
    assert r.status_code == 200, r.text
    doc = await _wait_ready(env, r.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    quick_calls = len(env.llm.cut_calls)
    assert quick_calls == 1
    rows = env.svc.db.all(
        "SELECT feature, alias, prompt_tokens, completion_tokens, elapsed_ms, cost "
        "FROM feature_calls ORDER BY id"
    )
    assert len(rows) == quick_calls
    assert rows[0]["feature"] == "cuts" and rows[0]["alias"] == "cutmodel"
    assert rows[0]["prompt_tokens"] == 120 and rows[0]["completion_tokens"] == 30
    assert rows[0]["elapsed_ms"] >= 0
    assert rows[0]["cost"] == pytest.approx((120 + 30) * 2.0 / 1_000_000)

    video = make_video(tmp_path / VID)
    env.svc.archive.store(VID, video, kind="video")
    env.llm.cut_answer = cut_answer
    r = await env.client.post(
        f"/v1/videos/{VID}/cuts", json={"preset": "cut-demo", "mode": "watched"}
    )
    assert r.status_code == 200, r.text
    doc = await _wait_ready(env, r.json()["request_id"])
    assert doc["state"] == "ready", doc.get("error")
    describe_calls = len(env.llm.describe_calls)
    assert describe_calls > 0
    cut_calls = len(env.llm.cut_calls)
    assert cut_calls > quick_calls

    rows = env.svc.db.all(
        "SELECT feature, alias, prompt_tokens, completion_tokens, elapsed_ms, cost "
        "FROM feature_calls ORDER BY id"
    )
    assert len(rows) == len(env.llm.calls)
    vision_rows = [row for row in rows if row["feature"] == "cuts_vision"]
    cut_rows = [row for row in rows if row["feature"] == "cuts"]
    assert len(vision_rows) == describe_calls
    assert len(cut_rows) == cut_calls
    for row in vision_rows:
        assert row["alias"] == "visionmodel"
        assert row["prompt_tokens"] == 120 and row["completion_tokens"] == 30
        assert row["elapsed_ms"] >= 0
        assert row["cost"] == pytest.approx((120 + 30) * 3.0 / 1_000_000)
    for row in cut_rows:
        assert row["alias"] == "cutmodel"
        assert row["prompt_tokens"] == 120 and row["completion_tokens"] == 30
        assert row["elapsed_ms"] >= 0
        assert row["cost"] == pytest.approx((120 + 30) * 2.0 / 1_000_000)


def test_cost_for_unknown_without_price(cfg):
    assert cost_for(cfg, "worker", 1_000, 500) is None


def test_cost_for_estimated_from_price(cfg):
    cfg.usage.price_usd_per_million = {"worker": 2.0}
    # 1500 tokens at $2 per 1M tokens = $0.003
    assert cost_for(cfg, "worker", 1_000, 500) == 0.003


def test_median_p90_values():
    assert median_p90([]) == (None, None)
    assert median_p90([100.0]) == (100.0, 100.0)
    # median of [10,20,30,40] is 25; the 90th percentile interpolates to 37
    assert median_p90([10.0, 20.0, 30.0, 40.0]) == (25.0, 37.0)


def test_feature_usage_records_stats_and_sweep():
    db = Database(":memory:")
    usage = FeatureUsage(db)
    # an empty feature reports zeroed, unknown stats
    assert usage.stats("analysis", "worker", 7)["calls"] == 0
    usage.record("analysis", "worker", 120, 1_000, 500, 0.003)
    usage.record("analysis", "worker", 300, 2_000, 1_000, 0.006)
    stats = usage.stats("analysis", "worker", 7)
    assert stats["calls"] == 2
    assert stats["prompt_tokens"] == 3_000
    assert stats["completion_tokens"] == 1_500
    assert stats["tokens"] == 4_500
    assert stats["cost"] == 0.009
    assert stats["median_ms"] == 210.0
    assert stats["samples"] == 2
    # a sweep drops rows older than the retention window (there are none here)
    assert usage.sweep(30) == 0


def test_feature_run_accumulates_cost_and_time():
    with feature_run() as run:
        assert run is not None
        run_accumulate(0.001)
        run_accumulate(0.002)
        run_accumulate(None)  # unknown cost is ignored
        run_accumulate(0.0)  # a zero cost is ignored
    assert run["cost"] == 0.003
    assert run["elapsed_s"] >= 0.0


def test_feature_store_override_and_current_alias():
    db = Database(":memory:")
    store = FeatureStore(cfg_for_store(), db)
    # the feature runs on its config default until the admin overrides it
    assert store.override_for("analysis") is None
    assert store.current_alias("analysis") == "worker"
    doc = store.set_alias("analysis", "smart", "owner")
    assert doc["alias"] == "smart" and doc["overridden"] is True
    # the override wins over the config default for what the feature runs on now
    assert store.current_alias("analysis") == "smart"
    # resetting drops the override and returns to the config default
    assert store.reset("analysis", "owner")["alias"] == "worker"
    assert store.current_alias("analysis") == "worker"


def cfg_for_store():
    from utubot.config import Config, UsageConfig

    c = Config()
    # a store with a plain analysis task whose default model is the "worker" alias.
    c.llm.analysis = LLMTask(model="worker", max_tokens=900)
    c.usage = UsageConfig()
    return c


def test_a_database_from_before_the_feature_tables_opens_with_its_data_intact(tmp_path):
    import sqlite3

    path = tmp_path / "old.db"
    conn = sqlite3.connect(path)
    conn.execute(
        "CREATE TABLE transcripts(video_id TEXT PRIMARY KEY, lang TEXT, source TEXT NOT NULL,"
        " text TEXT NOT NULL, fetched_at REAL NOT NULL)"
    )
    conn.execute("INSERT INTO transcripts VALUES('vid','en','asr','kept words',1.0)")
    conn.commit()
    conn.close()
    db = Database(path)
    assert db.one("SELECT text FROM transcripts WHERE video_id='vid'")["text"] == "kept words"
    usage = FeatureUsage(db)
    usage.record("summary", "worker", 10, 1, 1, None)
    assert db.one("SELECT COUNT(*) n FROM feature_calls")["n"] == 1


def test_recording_sweeps_old_rows_once_a_day(tmp_path):
    db = Database(tmp_path / "s.db")
    db.execute(
        "INSERT INTO feature_calls(feature,alias,ts,elapsed_ms,prompt_tokens,completion_tokens)"
        " VALUES('summary','worker',1.0,1,1,1)"
    )
    FeatureUsage(db, keep_days=30).record("summary", "worker", 10, 1, 1, None)
    assert db.one("SELECT COUNT(*) n FROM feature_calls")["n"] == 1
