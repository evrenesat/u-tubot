"""Voice prompts: the phone's recording goes to the gateway and only the text comes back."""

from __future__ import annotations

import httpx

from utubot.speech import MSG_BUSY, MSG_EMPTY, MSG_NOT_CONFIGURED, MSG_TOO_LARGE


def speech_cfg(env):
    env.cfg.speech.alias = "stt"
    env.cfg.speech.per_user_per_min = 10
    env.cfg.speech.max_upload_bytes = 4 * 1024 * 1024
    return env.cfg.speech


async def test_a_recording_becomes_text_through_the_alias(env):
    speech_cfg(env)
    recording = b"\x1aE\xdf\xa3 fake webm bytes"

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", recording, "audio/webm")},
    )

    assert r.status_code == 200, r.text
    assert r.json() == {"text": env.llm.audio_text, "language": "en"}
    assert env.llm.audio_calls[-1]["model"] == "stt"


async def test_the_configured_language_rides_along(env):
    speech = speech_cfg(env)
    speech.language = "en"

    r = await env.client.post(
        "/v1/speech", files={"audio": ("clip.m4a", b"aac bytes", "audio/mp4")}
    )

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1] == {
        "model": "stt",
        "response_format": "verbose_json",
        "language": "en",
    }


async def test_the_file_field_name_is_also_accepted(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"file": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1]["model"] == "stt"


async def test_the_client_language_hint_overrides_the_server_language(env):
    speech = speech_cfg(env)
    speech.language = "tr"  # the server default, sent when the client hints nothing

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"bytes", "audio/webm")},
        data={"language": "en"},
    )

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1] == {
        "model": "stt",
        "response_format": "verbose_json",
        "language": "en",
    }


async def test_without_a_hint_the_server_language_still_rides(env):
    speech = speech_cfg(env)
    speech.language = "de"

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1] == {
        "model": "stt",
        "response_format": "verbose_json",
        "language": "de",
    }


async def test_without_an_alias_it_says_not_configured_and_calls_nothing(env):
    env.cfg.speech.alias = ""

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    assert r.json() == {"error": MSG_NOT_CONFIGURED}
    assert env.llm.audio_calls == []


async def test_an_empty_recording_is_refused_plainly(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"", "audio/webm")})

    assert r.status_code == 400
    assert r.json() == {"error": MSG_EMPTY}
    assert env.llm.audio_calls == []


async def test_an_upload_over_the_speech_cap_is_rejected_before_the_read(env):
    speech = speech_cfg(env)
    speech.max_upload_bytes = 8

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"x" * 9, "audio/webm")})

    assert r.status_code == 413
    assert r.json() == {"error": "request too large"}
    assert env.llm.audio_calls == []


async def test_the_other_routes_keep_the_global_small_cap(env):
    speech_cfg(env)
    env.cfg.security.max_body_bytes = 100

    r = await env.client.post(
        "/v1/assess", json={"videos": [{"video_id": "aaaaaaaaaaa"} for _ in range(40)]}
    )

    assert r.status_code == 413
    assert r.json() == {"error": "request too large"}


async def test_the_per_user_rate_limit_stops_a_retry_loop(env):
    speech = speech_cfg(env)
    speech.per_user_per_min = 1

    first = await env.client.post(
        "/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")}
    )
    second = await env.client.post(
        "/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")}
    )

    assert first.status_code == 200, first.text
    assert second.status_code == 429
    assert second.json() == {"error": "rate limited"}


async def test_a_busy_engine_says_try_again_or_type_it(env):
    speech_cfg(env)
    env.llm.audio_status = 503

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    assert r.json() == {"error": MSG_BUSY}


async def test_a_speech_failure_is_recorded_in_the_ledger(env):
    speech_cfg(env)
    env.llm.audio_status = 503

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    (entry,) = [row for row in env.svc.ledger.recent(10) if row["component"] == "speech"]
    assert entry["operation"] == "speech"
    assert entry["message"] == MSG_BUSY
    assert entry["category"] == "model-error"
    assert entry["client"]


async def test_a_recording_with_no_audio_is_not_recorded(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"", "audio/webm")})

    assert r.status_code == 400
    assert r.json() == {"error": MSG_EMPTY}
    assert not [row for row in env.svc.ledger.recent(10) if row["component"] == "speech"]


async def test_an_upstream_refusal_says_try_again_or_type_it(env):
    speech_cfg(env)
    env.llm.audio_status = 400

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 502
    assert r.json()["error"] != MSG_TOO_LARGE


async def test_an_unreachable_gateway_says_try_again_or_type_it(env):
    speech_cfg(env)
    env.cfg.speech.max_upload_bytes = 4 * 1024 * 1024

    def unreachable(_request):
        raise httpx.ConnectError("the gateway is down")

    failing = httpx.MockTransport(unreachable)
    env.svc.speech._http = httpx.AsyncClient(transport=failing, timeout=1.0)

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    assert r.json() == {"error": MSG_BUSY}


async def test_a_bare_filename_gets_the_recording_extension(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"audio": ("recording", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert env.llm.audio_filenames[-1] == "recording.webm"


async def test_a_missing_provider_is_reported_as_not_configured(env):
    speech_cfg(env)
    env.cfg.speech.provider = "no-such-provider"

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 503
    assert r.json() == {"error": MSG_NOT_CONFIGURED}
    assert env.llm.audio_calls == []


async def test_the_users_own_voice_backend_is_the_alias_sent(env):
    speech_cfg(env)
    r = await env.client.put(
        "/v1/me/settings", json={"settings": {"voice": {"speech_alias": "stt-xtx"}}}
    )
    assert r.status_code == 200, r.text
    assert r.json()["settings"]["voice"] == {"speech_alias": "stt-xtx"}

    r = await env.client.post("/v1/speech", files={"audio": ("c.webm", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1]["model"] == "stt-xtx"


async def test_without_a_choice_the_voice_backend_follows_the_server_alias(env):
    speech_cfg(env)
    doc = (await env.client.get("/v1/me/settings")).json()
    assert doc["settings"]["voice"] == {"speech_alias": "stt"}
    assert doc["overrides"] == {}


async def test_a_voice_backend_the_gateway_does_not_list_is_refused(env):
    speech_cfg(env)
    r = await env.client.put(
        "/v1/me/settings", json={"settings": {"voice": {"speech_alias": "fast"}}}
    )
    assert r.status_code == 400
    assert "not a speech alias" in r.text


async def test_resetting_the_voice_backend_returns_to_the_server_alias(env):
    speech_cfg(env)
    await env.client.put(
        "/v1/me/settings", json={"settings": {"voice": {"speech_alias": "stt-xtx"}}}
    )
    r = await env.client.put(
        "/v1/me/settings", json={"settings": {"voice": {"speech_alias": None}}}
    )
    assert r.json()["settings"]["voice"] == {"speech_alias": "stt"}


async def test_backends_lists_the_speech_aliases_with_their_engines(env):
    speech_cfg(env)
    r = await env.client.get("/v1/speech/backends")
    body = r.json()
    assert r.status_code == 200 and body["listed"] is True
    assert body["default"] == "stt" and body["current"] == "stt"
    stt = body["backends"][0]
    assert stt["id"] == "stt" and stt["balanced"] is True
    assert [t["engine"] for t in stt["targets"]] == ["mac-omlx", "xtx-stt"]


async def test_backends_falls_back_to_the_alias_in_use_when_the_gateway_cannot_list(env):
    speech_cfg(env)
    env.llm.audio_models_status = 404  # an older gateway without the list
    body = (await env.client.get("/v1/speech/backends")).json()
    assert body["listed"] is False
    assert body["backends"] == [{"id": "stt", "targets": []}]


def _wav(seconds: int, rate: int = 8000) -> bytes:
    import io
    import wave

    out = io.BytesIO()
    with wave.open(out, "wb") as dst:
        dst.setnchannels(1)
        dst.setsampwidth(2)
        dst.setframerate(rate)
        dst.writeframes(b"\x10\x00" * (seconds * rate))
    return out.getvalue()


def test_a_long_wav_is_cut_into_pieces_that_keep_every_sample():
    import io
    import wave

    from utubot.speech import split_wav

    pieces = split_wav(_wav(100), 45)

    assert len(pieces) == 3
    frames = 0
    for piece in pieces:
        with wave.open(io.BytesIO(piece)) as src:
            assert src.getnframes() <= 45 * 8000
            frames += src.getnframes()
    assert frames == 100 * 8000


def test_a_short_or_unreadable_recording_is_not_cut():
    from utubot.speech import split_wav

    short = _wav(10)
    assert split_wav(short, 45) == [short]
    assert split_wav(b"not a wav", 45) == [b"not a wav"]


async def test_a_long_description_is_transcribed_in_pieces_and_joined(env):
    speech = speech_cfg(env)
    speech.chunk_s = 45

    r = await env.client.post("/v1/speech", files={"audio": ("clip.wav", _wav(100), "audio/wav")})

    assert r.status_code == 200, r.text
    assert len(env.llm.audio_calls) == 3
    assert r.json()["text"] == " ".join([env.llm.audio_text] * 3)


async def test_the_recogniser_gets_the_context_as_its_prompt(env):
    speech_cfg(env)

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"bytes", "audio/webm")},
        data={"context": "Stargate SG-1. Kid, Teal'c"},
    )

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1]["prompt"] == "Stargate SG-1. Kid, Teal'c"


async def test_without_context_the_recogniser_gets_no_prompt(env):
    speech_cfg(env)

    r = await env.client.post("/v1/speech", files={"audio": ("clip.webm", b"bytes", "audio/webm")})

    assert r.status_code == 200, r.text
    assert "prompt" not in env.llm.audio_calls[-1]


async def test_the_recogniser_prompt_is_cut_to_its_limit(env):
    speech_cfg(env)

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"bytes", "audio/webm")},
        data={"context": "x" * 601},
    )

    assert r.status_code == 200, r.text
    assert env.llm.audio_calls[-1]["prompt"] == "x" * 600


async def test_a_blank_context_sends_no_prompt(env):
    speech_cfg(env)

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"bytes", "audio/webm")},
        data={"context": "   "},
    )

    assert r.status_code == 200, r.text
    assert "prompt" not in env.llm.audio_calls[-1]


async def test_the_prompt_is_sent_with_every_chunk_of_a_long_recording(env):
    speech = speech_cfg(env)
    speech.chunk_s = 45

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.wav", _wav(100), "audio/wav")},
        data={"context": "Stargate SG-1"},
    )

    assert r.status_code == 200, r.text
    assert len(env.llm.audio_calls) == 3
    for call in env.llm.audio_calls:
        assert call["prompt"] == "Stargate SG-1"


async def test_a_recogniser_that_refuses_the_prompt_is_asked_once_more_without_it(env):
    speech_cfg(env)

    class RefusingPrompt(httpx.MockTransport):
        """Answers 400 when the form carries a prompt, 200 without it."""

        def __init__(self):
            super().__init__(self._handle)
            self.requests = []

        async def _handle(self, request):
            body = (await request.aread()).decode()
            has_prompt = 'name="prompt"' in body
            self.requests.append(has_prompt)
            if has_prompt:
                return httpx.Response(400, json={"error": "unknown field"})
            return httpx.Response(200, json={"text": env.llm.audio_text, "language": "english"})

    refusing = RefusingPrompt()
    env.svc.speech._http = httpx.AsyncClient(transport=refusing, timeout=1.0)

    r = await env.client.post(
        "/v1/speech",
        files={"audio": ("clip.webm", b"bytes", "audio/webm")},
        data={"context": "Stargate SG-1"},
    )

    assert r.status_code == 200, r.text
    assert r.json()["text"] == env.llm.audio_text
    assert refusing.requests == [True, False]


async def test_the_prompt_text_is_not_logged(env, caplog):
    speech_cfg(env)

    with caplog.at_level("INFO", logger="utubot.speech"):
        r = await env.client.post(
            "/v1/speech",
            files={"audio": ("clip.webm", b"bytes", "audio/webm")},
            data={"context": "secret names on screen"},
        )

    assert r.status_code == 200, r.text
    assert "secret names on screen" not in caplog.text
