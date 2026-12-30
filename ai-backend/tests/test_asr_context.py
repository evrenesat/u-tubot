"""ASR context: the recogniser is primed with the title, episode and cast from the TV's screen when the phone sends no context."""

from __future__ import annotations

import json

from tests.test_research import ask, finished, tv, world  # noqa: F401


async def test_the_recogniser_prompt_comes_from_the_tv_screen_when_the_client_sends_none(env):
    """With a fresh SG-1 screen stored and no client context, the recogniser gets a prompt naming the show, episode and cast."""
    env.cfg.speech.alias = "stt"

    # Store a fresh SG-1 screen using the proper API
    sg1_state = {
        "screen": "film",
        "title": "Stargate SG-1 · S05E10 · 2001",
        "film": {
            "id": "imdb:tt0204993:S5E10",
            "name": "Stargate SG-1",
            "stream_url": "https://films.example/sg1.mp4",
            "season": 5,
            "episode": 10,
        },
        "position_s": 848.0,
    }
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=sg1_state)

    # Seed the catalogue with cast
    env.svc.db.execute(
        "INSERT OR REPLACE INTO film_episode_lists"
        "(title_id,fetched_ms,ok_ms,episode_count,error,cast_json) VALUES(?,?,?,?,'',?)",
        [
            "tt0204993",
            1000,
            1000,
            1,
            json.dumps(
                [
                    "Christopher Judge (Teal'c)",
                    "Richard Dean Anderson (Jack O'Neill)",
                    "Amanda Tapping (Samantha Carter)",
                ]
            ),
        ],
    )

    # Post a recording with no context field
    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"fake audio bytes", "audio/webm")},
    )

    assert r.status_code == 200, r.text

    # The prompt should contain the title, episode tag and cast
    last_call = env.llm.audio_calls[-1]
    assert "prompt" in last_call
    prompt = last_call["prompt"]
    assert "Stargate SG-1" in prompt
    assert "S05E10" in prompt
    # The cast should be listed (we just check that some cast names appear)
    assert "Judge" in prompt or "Anderson" in prompt or "Tapping" in prompt


async def test_a_client_context_wins_over_the_screen(env):
    """When the client sends a context field, it is used instead of building one from the screen."""
    env.cfg.speech.alias = "stt"

    # Store a fresh screen using the API
    sg1_state = {
        "screen": "film",
        "title": "Stargate SG-1 · S05E10 · 2001",
        "film": {
            "id": "imdb:tt0204993:S5E10",
            "name": "Stargate SG-1",
            "stream_url": "https://films.example/sg1.mp4",
            "season": 5,
            "episode": 10,
        },
    }
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=sg1_state)

    # Post a recording with a client-provided context
    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"fake audio bytes", "audio/webm")},
        data={"context": "client-provided context here"},
    )

    assert r.status_code == 200, r.text

    # The prompt should be the client's context, not the screen-derived one
    last_call = env.llm.audio_calls[-1]
    assert last_call.get("prompt") == "client-provided context here"


async def test_a_stale_screen_gives_no_prompt(env):
    """A screen older than the fresh limit gives no prompt."""
    env.cfg.speech.alias = "stt"
    env.cfg.research.screen_max_age_s = 60.0

    # Store a screen using the API
    sg1_state = {
        "screen": "film",
        "title": "Stargate SG-1 · S05E10 · 2001",
        "film": {
            "id": "imdb:tt0204993:S5E10",
            "name": "Stargate SG-1",
            "season": 5,
            "episode": 10,
        },
    }
    device_id, client = await tv(env)
    await client.post("/v1/device/screen", json=sg1_state)

    # Make the screen stale (2 minutes old, limit is 60s)
    import time

    env.svc.db.execute(
        "UPDATE screen_state SET received_at=? WHERE device_id=?",
        [time.time() - 120, device_id],
    )

    # Post a recording with no context
    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"fake audio bytes", "audio/webm")},
    )

    assert r.status_code == 200, r.text

    # No prompt should be sent because the screen is stale
    last_call = env.llm.audio_calls[-1]
    prompt = last_call.get("prompt")
    assert not prompt or prompt.strip() == ""


async def test_no_tv_gives_no_prompt(env):
    """When no TV is paired (no screen stored), the request goes through with no prompt."""
    env.cfg.speech.alias = "stt"

    # No screen stored for alice

    # Post a recording with no context
    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"fake audio bytes", "audio/webm")},
    )

    assert r.status_code == 200, r.text

    # No prompt should be sent
    last_call = env.llm.audio_calls[-1]
    prompt = last_call.get("prompt")
    assert not prompt or prompt.strip() == ""


async def test_the_prompt_has_only_title_episode_and_cast(env):
    """The prompt contains only the title, episode tag and cast names — never the position or any spoiler."""
    env.cfg.speech.alias = "stt"

    # Store a fresh screen with position and other data
    sg1_state = {
        "screen": "film",
        "title": "Stargate SG-1 · S05E10 · 2001",
        "film": {
            "id": "imdb:tt0204993:S5E10",
            "name": "Stargate SG-1",
            "season": 5,
            "episode": 10,
        },
        "position_s": 848.0,
        "duration_s": 2700.0,
    }
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=sg1_state)

    # Seed the catalogue with cast and a synopsis that has spoilers
    env.svc.db.execute(
        "INSERT OR REPLACE INTO film_episode_lists"
        "(title_id,fetched_ms,ok_ms,episode_count,error,cast_json) VALUES(?,?,?,?,'',?)",
        [
            "tt0204993",
            1000,
            1000,
            1,
            json.dumps(["Christopher Judge (Teal'c)", "Richard Dean Anderson"]),
        ],
    )
    env.svc.db.execute(
        "INSERT OR REPLACE INTO film_episodes"
        "(title_id,season,episode,name,synopsis) VALUES(?,?,?,?,?)",
        ["tt0204993", 5, 10, "2001", "The team meets Kid. Later, Kid is revealed to be a spy."],
    )

    # Post a recording with no context
    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"fake audio bytes", "audio/webm")},
    )

    assert r.status_code == 200, r.text

    # The prompt should have title, episode and cast, but NOT position or spoiler
    last_call = env.llm.audio_calls[-1]
    prompt = last_call.get("prompt", "")
    assert "Stargate SG-1" in prompt
    assert "S05E10" in prompt
    assert "Judge" in prompt

    # Should NOT contain position or spoiler text
    assert "848" not in prompt  # position
    assert "spy" not in prompt.lower()  # spoiler from synopsis


async def test_scene_cast_max_zero_leaves_the_cast_out_of_the_prompt(env):
    """A zero cast limit leaves the cast out cleanly, with no trailing separator."""
    env.cfg.speech.alias = "stt"
    env.cfg.research.scene_cast_max = 0

    sg1_state = {
        "screen": "film",
        "title": "Stargate SG-1 · S05E10 · 2001",
        "film": {
            "id": "imdb:tt0204993:S5E10",
            "name": "Stargate SG-1",
            "season": 5,
            "episode": 10,
        },
    }
    _, client = await tv(env)
    await client.post("/v1/device/screen", json=sg1_state)

    env.svc.db.execute(
        "INSERT OR REPLACE INTO film_episode_lists"
        "(title_id,fetched_ms,ok_ms,episode_count,error,cast_json) VALUES(?,?,?,?,'',?)",
        ["tt0204993", 1000, 1000, 1, json.dumps(["Christopher Judge (Teal'c)"])],
    )

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"fake audio bytes", "audio/webm")},
    )

    assert r.status_code == 200, r.text
    last_call = env.llm.audio_calls[-1]
    assert last_call.get("prompt") == "Stargate SG-1. S05E10"


async def test_a_failure_in_building_the_context_still_transcribes(env):
    """If building the ASR context fails (e.g., bad stored screen), the recording is still transcribed with no prompt."""
    env.cfg.speech.alias = "stt"

    # Store a screen using the API first, then corrupt it
    sg1_state = {
        "screen": "film",
        "title": "Stargate SG-1",
        "film": {"id": "imdb:tt0204993:S5E10", "name": "Stargate SG-1"},
    }
    device_id, client = await tv(env)
    await client.post("/v1/device/screen", json=sg1_state)

    # Now corrupt the stored JSON to make asr_context fail
    env.svc.db.execute(
        "UPDATE screen_state SET body=? WHERE device_id=?",
        ["{invalid json", device_id],
    )

    # Post a recording with no context
    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"fake audio bytes", "audio/webm")},
    )

    # Should still succeed (200) even though context building failed
    assert r.status_code == 200, r.text

    # The recording should be transcribed with no prompt
    last_call = env.llm.audio_calls[-1]
    prompt = last_call.get("prompt")
    assert not prompt or prompt.strip() == ""
