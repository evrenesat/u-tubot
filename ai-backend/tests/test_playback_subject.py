"""The subject a TV screen shows: a video, a film or episode, any other player, or nothing (a menu, the app left)."""

from __future__ import annotations

from utubot.playback_subject import KIND_FILM, KIND_OTHER, KIND_VIDEO, subject_of
from utubot.screens import validate_state


def test_a_youtube_video_keys_by_its_video_id_as_before():
    subject = subject_of(
        validate_state(
            {
                "screen": "player",
                "video_id": "abcdefghijk",
                "title": "A video",
                "position_s": 12,
                "duration_s": 600,
                "paused": True,
                "speed": 1.5,
            }
        )
    )
    assert subject.kind == KIND_VIDEO
    assert subject.context_key == "video:abcdefghijk"
    assert subject.media_id == "abcdefghijk"
    assert (subject.title, subject.position_s, subject.duration_s) == ("A video", 12.0, 600.0)
    assert (subject.paused, subject.speed) == (True, 1.5)


def test_a_film_keys_by_its_release_id_and_shows_its_name():
    subject = subject_of(
        validate_state(
            {
                "screen": "film",
                "film": {
                    "id": "f9a8b7c6d5",
                    "name": "Farscape",
                    "stream_url": "https://x.example/a.mkv",
                },
                "position_s": 1506,
                "duration_s": 2700,
            }
        )
    )
    assert subject.kind == KIND_FILM
    assert subject.context_key == "film:f9a8b7c6d5"
    assert subject.media_id == "f9a8b7c6d5"
    assert subject.title == "Farscape"
    assert subject.position_s == 1506.0


def test_a_series_episode_keys_by_imdb_season_and_episode_when_the_tv_sends_them():
    subject = subject_of(
        validate_state(
            {
                "screen": "film",
                "film": {
                    "id": "f9a8b7c6d5",
                    "name": "Farscape S04E13",
                    "imdb": "tt0212671",
                    "season": 4,
                    "episode": 13,
                },
                "position_s": 1506,
            }
        )
    )
    assert subject.context_key == "film:imdb:tt0212671:4:13"
    assert subject.media_id == "f9a8b7c6d5"


def test_an_episode_without_a_season_or_episode_number_keeps_the_release_key():
    subject = subject_of(
        validate_state(
            {
                "screen": "film",
                "film": {"id": "f1", "name": "A film", "imdb": "tt0111161"},
                "position_s": 5,
            }
        )
    )
    assert subject.context_key == "film:f1"


def test_another_player_keys_by_a_stable_hash_of_its_title():
    state = validate_state(
        {"screen": "other", "title": "Some Live Stream", "position_s": 30, "duration_s": 3600}
    )
    first = subject_of(state)
    second = subject_of(dict(state, position_s=999))
    assert first.kind == KIND_OTHER
    assert first.key == second.key and len(first.key) == 16
    assert first.media_id is None
    assert subject_of(dict(state, title="Another")).key != first.key


def test_a_menu_or_the_app_left_is_no_subject():
    assert subject_of(validate_state({"screen": "browse", "visible": []})) is None
    assert subject_of(validate_state({"screen": "away"})) is None
    assert (
        subject_of(validate_state({"screen": "other", "title": "Settings", "position_s": 3}))
        is None
    )


def test_a_player_without_a_video_id_is_another_player_and_needs_a_position_to_be_a_subject():
    other = subject_of(
        validate_state({"screen": "player", "title": "x", "position_s": 3, "duration_s": 9})
    )
    assert other.kind == KIND_OTHER
    assert (
        subject_of(validate_state({"screen": "player", "video_id": "abcdefghijk", "title": "x"}))
        is None
    )


def test_a_film_without_an_id_is_no_subject():
    assert (
        subject_of(validate_state({"screen": "film", "film": {"name": "x"}, "position_s": 3}))
        is None
    )
