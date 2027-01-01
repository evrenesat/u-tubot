"""The emulator mock backend: its HTTP surface and its cut modes, from the one stdlib script."""

from __future__ import annotations

import contextlib
import importlib.util
import re
import socket
import subprocess
import sys
import time
from functools import cmp_to_key
from pathlib import Path

import httpx
import pytest

REPO = Path(__file__).resolve().parents[2]
MOCK = REPO / "scripts" / "emulator_mock_backend.py"


def free_port() -> int:
    with contextlib.closing(socket.socket()) as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


class Mock:
    def __init__(self, user: str | None = None):
        self.port = free_port()
        self.second = f"http://127.0.0.3:{self.port}"
        self.base = f"http://127.0.0.2:{self.port}"
        command = [
            sys.executable,
            str(MOCK),
            "--port",
            str(self.port),
            "--host",
            "127.0.0.2",
            "--host",
            "127.0.0.3",
            "--base",
            self.base,
        ]
        if user:
            command += ["--user", user]
        self.process = subprocess.Popen(
            command, stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL
        )
        self.client = httpx.Client(trust_env=False, timeout=30)
        self.wait_ready()

    def wait_ready(self) -> None:
        deadline = time.time() + 15
        while time.time() < deadline:
            try:
                if self.client.get(self.base + "/v1/health").status_code == 200:
                    return
            except httpx.HTTPError:
                pass
            time.sleep(0.05)
        raise RuntimeError("the mock backend did not start")

    def get(self, path: str, **kwargs):
        return self.client.get(self.base + path, **kwargs)

    def post(self, path: str, **kwargs):
        return self.client.post(self.base + path, **kwargs)

    def put(self, path: str, **kwargs):
        return self.client.put(self.base + path, **kwargs)

    def delete(self, path: str, **kwargs):
        return self.client.delete(self.base + path, **kwargs)

    def close(self) -> None:
        self.client.close()
        self.process.terminate()
        with contextlib.suppress(subprocess.TimeoutExpired):
            self.process.wait(timeout=10)


@pytest.fixture
def mock():
    server = Mock()
    try:
        yield server
    finally:
        server.close()


def tv_number(part: str) -> int:
    try:
        return int(part)
    except ValueError:
        return 0


def tv_compare(a: str, b: str) -> int:
    left = re.split(r"[.+-]", a)
    right = re.split(r"[.+-]", b)
    for i in range(max(len(left), len(right))):
        x = tv_number(left[i]) if i < len(left) else 0
        y = tv_number(right[i]) if i < len(right) else 0
        if x != y:
            return -1 if x < y else 1
    return 0


def test_changelog_serves_both_kinds_newest_first(mock):
    for kind, count in (("app", 6), ("backend", 2)):
        response = mock.get(f"/v1/changelog?kind={kind}")
        assert response.status_code == 200
        payload = response.json()
        assert payload["kind"] == kind
        assert len(payload["entries"]) == count
        times = [entry["at"] for entry in payload["entries"]]
        assert all(isinstance(value, int) and not isinstance(value, bool) for value in times)
        assert times == sorted(times, reverse=True)
        for entry in payload["entries"]:
            assert entry["kind"] == kind
            assert entry["commit"] == ""
            assert all(change["pr"] is None for change in entry["changes"])
    app = mock.get("/v1/changelog?kind=app").json()
    assert app["current"] is None
    backend = mock.get("/v1/changelog").json()
    assert backend["kind"] == "backend"
    assert backend["current"] == "mock"
    assert all(
        len(entry["changes"]) == 1 and entry["changes"][0]["group"] == "fixes"
        for entry in backend["entries"]
    )
    assert mock.get("/v1/changelog?kind=x").status_code == 400
    assert mock.get("/v1/changelog?kind=").status_code == 400


def test_changelog_app_history_surrounds_the_debug_build(mock):
    entries = mock.get("/v1/changelog?kind=app").json()["entries"]
    versions = [entry["version"] for entry in entries]
    assert versions == ["0.3.2", "0.3.1", "0.3.0-dev", "0.2.9", "0.2.8", "0.2.7"]
    assert entries[3]["changes"] == []
    for entry in entries[:3] + entries[4:]:
        assert [change["group"] for change in entry["changes"]] == ["features", "fixes", "other"]
    ordered = sorted(
        entries, key=cmp_to_key(lambda a, b: tv_compare(a["version"], b["version"])), reverse=True
    )
    assert [entry["version"] for entry in ordered] == versions
    debug_index = versions.index("0.3.0-dev")
    above = ordered[:debug_index]
    below = ordered[debug_index + 1 :]
    assert sum(bool(entry["changes"]) for entry in above) == 2
    assert sum(bool(entry["changes"]) for entry in below) == 2
    assert all(tv_compare(entry["version"], "0.3.0-dev") > 0 for entry in above)
    assert all(tv_compare(entry["version"], "0.3.0-dev") < 0 for entry in below)


def test_request_log_records_a_request_without_header_values(mock):
    mock.get("/__mock/requests?clear=1")
    mock.get("/v1/health")
    mock.get(
        "/v1/me",
        headers={
            "Authorization": "Bearer secret",
            "Cookie": "session=x",
            "Origin": "https://example.com",
        },
    )
    entries = mock.get("/__mock/requests").json()["requests"]
    assert entries[0] == {
        "method": "GET",
        "path": "/v1/health",
        "query": "",
        "authorization": False,
        "cookie": False,
        "origin": False,
    }
    assert (
        entries[1]["authorization"] is True
        and entries[1]["cookie"] is True
        and entries[1]["origin"] is True
    )
    assert not any(entry["path"].startswith("/__mock/") for entry in entries)
    assert all("secret" not in repr(entry) for entry in entries)
    assert mock.get("/__mock/requests?clear=1").json() == {"requests": []}
    assert mock.get("/__mock/requests").json() == {"requests": []}


def test_delete_is_logged_and_held_like_the_other_methods(mock):
    video = "hhhhhhhhhhh"
    created = mock.post(f"/v1/videos/{video}/cuts", json={"await_prompt": True}).json()
    request = mock.get("/v1/cut-requests").json()["requests"][0]
    assert created["state"] == "waiting"
    mock.get("/__mock/requests?clear=1")
    started = time.time()
    assert mock.delete(f"/v1/cut-requests/{request['id']}").status_code == 200
    assert time.time() - started < 1.0
    mock.get(f"/__mock/hold?path=/v1/cut-requests/{request['id']}&seconds=1")
    started = time.time()
    dismissed = mock.delete(f"/v1/cut-requests/{request['id']}").json()
    assert dismissed["state"] == "dismissed"
    assert time.time() - started >= 0.8
    mock.get("/__mock/hold?seconds=0")
    entries = mock.get("/__mock/requests").json()["requests"]
    assert [(entry["method"], entry["path"]) for entry in entries] == [
        ("DELETE", f"/v1/cut-requests/{request['id']}"),
        ("DELETE", f"/v1/cut-requests/{request['id']}"),
    ]


def test_options_answers_405_and_is_logged(mock):
    mock.get("/__mock/requests?clear=1")
    answer = mock.client.options(mock.base + "/v1/me")
    assert answer.status_code == 405
    entries = mock.get("/__mock/requests").json()["requests"]
    assert entries == [
        {
            "method": "OPTIONS",
            "path": "/v1/me",
            "query": "",
            "authorization": False,
            "cookie": False,
            "origin": False,
        }
    ]


def test_host_listens_on_each_given_address_only(mock):
    assert mock.get("/v1/health").status_code == 200
    assert mock.client.get(mock.second + "/v1/health").status_code == 200
    with pytest.raises(httpx.HTTPError):
        mock.client.get(f"http://127.0.0.1:{mock.port}/v1/health")


def test_pairing_user_control():
    server = Mock(user="alice")
    try:
        pair = server.post("/v1/pair", json={"code": "123456", "device": "Firefox (desktop)"})
        assert pair.json() == {"token": "utb_emulator", "user": "alice"}
        assert server.get("/v1/me").json()["user"] == "alice"
    finally:
        server.close()


def test_setup_can_answer_another_origin_and_takes_the_default_back(mock):
    mock.get("/__mock/setup?backend=" + mock.second)
    assert mock.get("/setup.json").json()["backend_url"] == mock.second
    mock.get("/__mock/setup?backend=")
    assert mock.get("/setup.json").json()["backend_url"] == mock.base


def test_hold_delays_a_matching_request_and_seconds_zero_clears_it(mock):
    video = "aaaaaaaaaaa"
    mock.get("/__mock/set?delay=0")
    mock.get(f"/__mock/hold?path=/v1/videos/{video}/summary&seconds=1")
    started = time.time()
    assert mock.get(f"/v1/videos/{video}/summary").status_code == 200
    assert time.time() - started >= 0.8
    mock.get("/__mock/hold?seconds=0")
    started = time.time()
    mock.get(f"/v1/videos/{video}/summary")
    assert time.time() - started < 0.5


def test_a_staged_status_answers_the_next_matching_requests_and_then_clears(mock):
    video = "eeeeeeeeeee"
    mock.get("/__mock/set?delay=0")
    assert mock.get("/__mock/status?status=429&retry_after=7&count=2").json() == {
        "status": 429,
        "retry_after": 7,
        "left": 2,
        "path": "/v1/videos/",
    }
    first = mock.get(f"/v1/videos/{video}/summary")
    assert first.status_code == 429 and first.headers["retry-after"] == "7"
    assert mock.get(f"/v1/videos/{video}/summary").status_code == 429
    # The staging is spent: the next answer of the same path is the server's own, and another path was never staged
    assert mock.get(f"/v1/videos/{video}/summary").status_code == 200
    assert mock.get("/v1/me").status_code == 200
    # A path can be named, so the pairing route can be staged too, and status=0 clears at once
    mock.get("/__mock/status?status=403&path=/v1/pair")
    assert mock.post("/v1/pair", json={"code": "123456", "device": "TV"}).status_code == 403
    assert mock.post("/v1/pair", json={"code": "123456", "device": "TV"}).status_code == 200
    mock.get("/__mock/status?status=500&count=3")
    mock.get("/__mock/status?status=0")
    assert mock.get("/__mock/status").json() == {
        "status": None,
        "retry_after": None,
        "left": 0,
        "path": "/v1/videos/",
    }
    assert mock.get(f"/v1/videos/{video}/summary").status_code == 200


def test_assess_verdicts_delay_and_failure(mock):
    video = "bbbbbbbbbbb"
    mock.get(f"/__mock/assess?video={video}&action=mark&label=Clickbait&status=ready&answer=Yes.")
    verdict = mock.post(
        "/v1/assess", json={"videos": [{"video_id": video}], "section": "home", "wait_ms": 1200}
    ).json()["results"][0]
    assert verdict["action"] == "mark"
    assert verdict["mark_label"] == "Clickbait"
    assert verdict["answer_short"] == "Yes."
    mock.get(f"/__mock/assess?video={video}&action=hide")
    verdict = mock.post(
        "/v1/assess", json={"videos": [{"video_id": video}], "section": "home"}
    ).json()["results"][0]
    assert verdict["action"] == "hide"
    mock.get("/__mock/assess?delay=0.6")
    started = time.time()
    mock.post("/v1/assess", json={"videos": [], "section": "home"})
    assert time.time() - started >= 0.5
    mock.get("/__mock/assess?fail=500")
    assert mock.post("/v1/assess", json={"videos": [], "section": "home"}).status_code == 500
    mock.get("/__mock/assess?fail=0")


def test_panel_prompt_can_be_refused(mock):
    video = "ccccccccccc"
    mock.get("/__mock/set?panel=404")
    assert mock.get(f"/v1/videos/{video}/summary?prompt=panel").status_code == 404
    mock.get("/__mock/set?panel=400")
    assert mock.get(f"/v1/videos/{video}/summary?prompt=panel").status_code == 400
    mock.get("/__mock/set?panel=ok")
    assert mock.get(f"/v1/videos/{video}/summary?prompt=panel").status_code == 200


def test_failed_mode_can_carry_a_reason(mock):
    video = "ddddddddddd"
    mock.get("/__mock/set?mode=failed&reason=private")
    answer = mock.get(f"/v1/videos/{video}/summary").json()
    assert answer["status"] == "failed"
    assert answer["reason"] == "private"
    mock.get("/__mock/set?mode=failed")
    assert "reason" not in mock.get(f"/v1/videos/{video}/summary").json()


def test_prompt_writes_import_refresh_and_default(mock):
    imported = mock.post(
        "/v1/prompts/import", json={"url": "https://example.com/sets/my-prompts.json"}
    ).json()
    assert imported["id"] == "my-prompts.json"
    keys = [
        prompt["key"]
        for prompt_set in mock.get("/v1/prompts").json()["sets"]
        for prompt in prompt_set["prompts"]
    ]
    assert imported["prompts"][0]["key"] in keys
    assert mock.post("/v1/prompts/refresh").json() == {"ok": True}
    changed = mock.put("/v1/prompts/default", json={"key": "builtin/takeaways"}).json()
    assert changed == {"default": "builtin/takeaways"}
    assert mock.get("/v1/prompts").json()["default"] == "builtin/takeaways"
    assert mock.put("/v1/prompts/default", json={"key": "unknown/none"}).status_code == 404


def test_processed_items_empty_failure_and_limit(mock):
    items = mock.get("/v1/processed?limit=2").json()["videos"]
    assert len(items) == 2
    assert items[0]["video_id"] == "dQw4w9WgXcQ"
    assert all("127.0.0.1" in item["thumbnail"] for item in items if item["thumbnail"])
    mock.get("/__mock/processed?state=empty")
    assert mock.get("/v1/processed").json() == {"videos": []}
    mock.get("/__mock/processed?state=fail")
    assert mock.get("/v1/processed").status_code == 500
    mock.get("/__mock/processed?state=items")
    assert mock.get("/v1/processed?limit=0").status_code == 400


def test_inbox_videos_groups_deliberate_rows_and_summary_only_rows(mock):
    body = mock.get("/v1/inbox/videos?limit=50").json()
    assert len(body["videos"]) == 7 and len(body["also_looked_at"]) == 2
    assert body["unread"] == 3
    nasa = next(t for t in body["videos"] if t["video_id"] == "abcdefghijk")
    assert nasa["title"] == "What NASA Found On Ganymede"
    assert len(nasa["results"]) == 5
    assert [r["kind"] for r in nasa["results"]][0] == "cut"
    long_tile = body["videos"][0]
    assert [p["kind"] for p in long_tile["pending"]] == ["cut", "captions"]
    assert all("__mock/thumb/" in t["thumbnail"] for t in body["videos"])
    assert mock.get("/__mock/inbox?state=empty").json()["state"] == "empty"
    assert mock.get("/v1/inbox/videos").json() == {"videos": [], "also_looked_at": [], "unread": 0}
    mock.get("/__mock/inbox?state=fail")
    assert mock.get("/v1/inbox/videos").status_code == 500
    mock.get("/__mock/inbox?state=items")
    assert mock.get("/v1/inbox/videos?limit=0").status_code == 400
    assert mock.post("/v1/inbox/read-all").json() == {"ok": True}
    thumb = mock.get("/__mock/thumb/abcdefghijk.png")
    assert thumb.status_code == 200 and thumb.headers["content-type"] == "image/png"


def test_the_continue_route_serves_a_film_and_a_series_with_an_etag(mock):
    first = mock.get("/v1/films/continue")
    assert first.status_code == 200, first.text
    body = first.json()
    assert set(body) >= {"seq", "generated_ms", "more", "items", "hidden"}

    film, series = body["items"]
    assert film["kind"] == "resume" and film["type"] == "movie"
    assert film["season"] == 0 and film["episode"] == 0
    assert series["kind"] == "next" and series["type"] == "series"
    assert (series["season"], series["episode"]) == (1, 4)
    assert series["id"].startswith(series["title_id"] + ":")

    etag = first.headers["etag"]
    again = mock.get("/v1/films/continue", headers={"If-None-Match": etag})
    assert again.status_code == 304 and again.headers["etag"] == etag


def test_the_films_routes_serve_the_library_and_the_scores(mock):
    library = mock.get("/v1/films/library").json()
    assert library["connected"] is True
    assert [i["title_id"] for i in library["items"]] == [
        "tt0000001",
        "tt0000002",
        "tt0000003",
        "tt0000004",
        "tt1000001",
        "tt1000002",
    ]
    assert mock.get("/v1/films/states").json() == {"seq": 0, "more": False, "items": []}
    assert (
        mock.put(
            "/v1/films/states", json={"title_id": "tt0000003", "state": "watched", "on": True}
        ).json()["ok"]
        is True
    )
    assert mock.get("/v1/films/catalogs").json() == {"connected": False, "rows": []}

    scores = mock.get("/v1/films/ratings", params={"ids": "tt0000003,tt9999999"}).json()
    assert scores["enabled"] is True
    assert scores["items"][0]["imdb"] == 7.9
    assert scores["items"][0]["rt_critics"] == 92 and scores["items"][0]["rt_audience"] == 85
    assert scores["items"][1]["imdb"] is None and scores["items"][1]["error"]

    mock.get("/__mock/ratings?on=0")
    assert mock.get("/v1/films/ratings", params={"ids": "tt0000003"}).json() == {
        "enabled": False,
        "items": [],
    }


def test_speech_route_answers_and_failures(mock):
    me = mock.get("/v1/me").json()["features"]
    assert me["speech"] is True and me["speech_max_s"] == 50 and me["speech_long_s"] == 120
    heard = mock.post("/v1/speech", files={"audio": ("recording.wav", b"RIFFdata", "audio/wav")})
    assert heard.status_code == 200 and heard.json() == {
        "text": "Keep the interview part and drop the ads.",
        "language": None,
    }
    mock.get("/__mock/speech?configured=0")
    assert mock.get("/v1/me").json()["features"]["speech"] is False
    assert mock.post(
        "/v1/speech", files={"audio": ("recording.wav", b"RIFF", "audio/wav")}
    ).json() == {"error": "Speech is not configured on this server; type the cut instead."}
    mock.get("/__mock/speech?configured=1&mode=busy")
    assert (
        mock.post(
            "/v1/speech", files={"audio": ("recording.wav", b"RIFF", "audio/wav")}
        ).status_code
        == 503
    )
    mock.get("/__mock/speech?mode=failed")
    assert (
        mock.post(
            "/v1/speech", files={"audio": ("recording.wav", b"RIFF", "audio/wav")}
        ).status_code
        == 502
    )
    mock.get("/__mock/speech?mode=empty")
    assert (
        mock.post(
            "/v1/speech", files={"audio": ("recording.wav", b"RIFF", "audio/wav")}
        ).status_code
        == 400
    )
    mock.get("/__mock/speech?mode=too_large")
    assert (
        mock.post(
            "/v1/speech", files={"audio": ("recording.wav", b"RIFF", "audio/wav")}
        ).status_code
        == 413
    )
    mock.get("/__mock/speech?mode=ok")
    assert (
        mock.post("/v1/speech", files={"audio": ("recording.wav", b"", "audio/wav")}).status_code
        == 400
    )


def test_cut_failure_control_fails_a_described_build(mock):
    video = "hhhhhhhhhhh"
    mock.get("/__mock/cuts?fail=no_captions&delay=0")
    created = mock.post(f"/v1/videos/{video}/cuts", json={"prompt": "keep the interview"}).json()
    doc = mock.get(f"/v1/cuts/{created['request_id']}").json()
    assert (
        doc["state"] == "failed" and doc["error"] == "This transcript has no timed speech to cut."
    )
    mock.get("/__mock/cuts?fail=no_picture&watched_delay=0")
    created = mock.post(
        f"/v1/videos/{video}/cuts", json={"prompt": "keep the interview", "mode": "watched"}
    ).json()
    doc = mock.get(f"/v1/cuts/{created['request_id']}").json()
    assert (
        doc["state"] == "failed"
        and doc["error"]
        == "Watched could not describe the video: no picture data. Use Quick instead."
    )
    assert doc["fallback"] == {"mode": "quick", "state": "none"}
    mock.get("/__mock/cuts?fail=busy")
    created = mock.post(f"/v1/videos/{video}/cuts", json={"prompt": "keep the interview"}).json()
    doc = mock.get(f"/v1/cuts/{created['request_id']}").json()
    assert doc["state"] == "failed" and doc["error"] == "The model service is busy; try again."
    mock.get("/__mock/cuts?fail=none")
    created = mock.post(f"/v1/videos/{video}/cuts", json={"prompt": "keep the interview"}).json()
    assert mock.get(f"/v1/cuts/{created['request_id']}").json()["state"] == "ready"


def test_the_episode_route_serves_score_and_guest_stars(mock):
    got = mock.get("/v1/films/episodes/tt1000001/1/1")
    assert got.status_code == 200, got.text
    body = got.json()
    assert body["title_id"] == "tt1000001"
    first = next(e for e in body["episodes"] if (e["season"], e["episode"]) == (1, 1))
    assert first["score"] == 8.4 and first["score_source"] == "IMDb"
    assert len(first["guest_stars"]) == 7 and first["guest_stars"][0] == {
        "name": "Mara Holt",
        "role": "Harbour Master",
    }
    assert mock.get("/v1/films/episodes/tt1000001/9/9").json()["episode_count"] == 18


def test_a_post_body_is_read_only_by_its_own_route(mock):
    # A body that is not JSON must not stop a POST from reaching its handler (the films router reads no body first)
    assert mock.post("/v1/pair", data=b"not json").status_code == 200
    # A multipart speech upload is not JSON either and reaches its own route
    assert (
        mock.post(
            "/v1/speech", files={"audio": ("recording.wav", b"RIFF", "audio/wav")}
        ).status_code
        == 200
    )
    # The Stremio account routes are not films routes: the films router does not answer them
    # (an unknown PUT lands on the mock's own catch-all, an unknown POST on its 404)
    assert (
        mock.post("/v1/films/stremio/login", json={"email": "a@b.c", "password": "x"}).status_code
        == 404
    )
    assert mock.put("/v1/films/stremio/sync", json={"enabled": True}).json() == {"ok": True}
    # The progress route still reads a JSON body
    assert mock.put("/v1/films/progress", json={"items": [{"title_id": "tt0000003"}]}).json() == {
        "ok": True,
        "stored": 1,
        "ignored": 0,
        "seq": 1,
    }


def test_defaults_still_answer_as_before(mock):
    setup = mock.get("/setup.json").json()
    assert setup["utubot_setup"] == 1
    assert setup["backend_url"] == mock.base
    assert setup["defaults"] == {"assess": True, "summary_panel": True}
    assert mock.post("/v1/pair", json={"code": "123456", "device": "TV"}).json() == {
        "token": "utb_emulator",
        "user": "emu",
    }
    assert mock.get("/v1/me").json()["user"] == "emu"
    verdict = mock.post(
        "/v1/assess", json={"videos": [{"video_id": "eeeeeeeeeee"}], "section": "home"}
    ).json()["results"][0]
    assert verdict["action"] == "none" and verdict["status"] == "ready"
    assert mock.get("/v1/prompts").json()["default"] == "builtin/tldr"
    assert mock.get("/v1/videos/fffffffffff/summary").json()["status"] == "ready"
    assert mock.get("/v1/videos/fffffffffff/captions").json()["status"] == "none"
    assert mock.get("/v1/videos/fffffffffff/cuts").json()["configured"] is True


def test_cuts_list_carries_an_etag_and_answers_304_on_revalidation(mock):
    video = "ggggggggggg"
    first = mock.get(f"/v1/videos/{video}/cuts")

    assert first.status_code == 200
    etag = first.headers["etag"]
    assert etag.startswith('"') and etag.endswith('"')
    assert "max-age=" in first.headers["cache-control"]

    # A re-validation with the stored ETag answers 304: the client keeps its cached list.
    again = mock.get(f"/v1/videos/{video}/cuts", headers={"If-None-Match": etag})
    assert again.status_code == 304
    assert again.headers["etag"] == etag

    # Without the conditional header the list is served again with the same (stable) ETag.
    once_more = mock.get(f"/v1/videos/{video}/cuts")
    assert once_more.status_code == 200 and once_more.headers["etag"] == etag


ROOT = REPO
SCRIPT = MOCK


def load_mock():
    spec = importlib.util.spec_from_file_location("emulator_mock_backend", SCRIPT)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def test_the_mock_lists_quick_and_watched_modes():
    mock = load_mock()

    assert [mode["id"] for mode in mock.CUT_MODES] == ["quick", "watched"]


def test_a_watched_cut_document_carries_its_shape():
    mock = load_mock()

    doc = mock.cut_document(240_000, "abcdefghijk", mode="watched")

    assert doc["mode"] == "watched"
    assert doc["watched"]["grids"] > 0
    assert doc["kept_ms"] < doc["duration_ms"]


def test_the_mock_serves_the_briefing_template_and_its_fixture(mock):
    page = mock.get("/briefing/")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert 'src="/ui/briefing/js/main.js"' in page.text
    assert "script-src 'self'" in page.headers["content-security-policy"]
    js = mock.get("/ui/briefing/js/main.js")
    assert js.status_code == 200 and js.headers["content-type"] == "text/javascript"
    fixture = mock.get("/ui/briefing/fixtures/demo.json")
    assert fixture.status_code == 200 and fixture.json()["title"].startswith("Dunes")
    picture = mock.get("/ui/briefing/fixtures/img/dune.png")
    assert picture.status_code == 200 and picture.headers["content-type"] == "image/png"
    assert mock.get("/ui/briefing/../app.py").status_code == 404


def test_the_mock_serves_a_briefing_by_id_with_a_view_token(mock):
    token = mock.post(
        "/v1/device/briefings/demo-briefing-01/view", headers={"Authorization": "Bearer x"}
    )
    assert token.status_code == 200 and token.json()["url"].startswith("/b/demo-briefing-01?token=")
    assert mock.get("/b/demo-briefing-01").status_code == 401
    page = mock.get("/b/demo-briefing-01?token=utbv_emulator")
    assert page.status_code == 200 and "text/html" in page.headers["content-type"]
    assert mock.get("/v1/me/briefings/demo-briefing-01").status_code == 401
    doc = mock.get("/v1/me/briefings/demo-briefing-01?token=utbv_emulator")
    assert doc.status_code == 200 and doc.json()["id"] == "demo-briefing-01"
    asset = mock.get("/v1/me/briefings/demo-briefing-01/assets/cover-1?token=utbv_emulator")
    assert asset.status_code == 200 and asset.headers["content-type"] == "image/jpeg"


def test_a_mock_preset_state_is_per_mode():
    mock = load_mock()

    mock.CUT_READY["abcdefghijk"] = {
        "mode": "watched",
        "preset_id": "cut-no-filler",
        "failed": False,
    }

    assert mock.preset_state("abcdefghijk", "cut-no-filler", "watched") == "ready"
    assert mock.preset_state("abcdefghijk", "cut-no-filler", "quick") == "none"


def test_voice_routes_are_off_until_switched_on_and_follow_the_contract(mock):
    assert "voice" not in mock.get("/v1/me").json()["features"]
    assert "realtime_url" not in mock.get("/setup.json").json()
    assert mock.get("/v1/me/voice").status_code == 404
    mock.get("/__mock/voice?enabled=1")
    me = mock.get("/v1/me").json()
    assert me["features"]["voice"] is True and me["device"]["id"] == "emulator"
    assert me["voice"]["enabled"] is False
    assert mock.get("/setup.json").json()["realtime_url"].endswith("/rt")
    path = "/v1/me/devices/emulator/voice"
    assert mock.put(path, json={"enabled": True}).status_code == 400
    assert mock.put(path, json={"enabled": True, "consent_version": 1}).json()["enabled"] is True
    filed = mock.post("/v1/voice/commands", json={"text": "pause", "tool": "pause"}).json()
    listing = mock.get("/v1/voice/commands").json()
    assert filed["stored"] is True and listing["commands"][0]["tool"] == "pause"
    assert mock.delete(f"/v1/voice/commands/{filed['id']}").status_code == 200
    assert mock.delete(f"/v1/voice/commands/{filed['id']}").status_code == 404
    mock.put("/v1/me/voice", json={"all_off": True})
    assert mock.get("/v1/me").json()["voice"]["enabled"] is False
