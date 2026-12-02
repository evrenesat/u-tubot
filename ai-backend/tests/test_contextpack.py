from __future__ import annotations

import json

import pytest

from utubot import contextpack
from utubot.contextpack import (
    AUDIENCE_VISION,
    AUDIENCE_WATCHALONG,
    AUDIENCE_WRITER,
    INTENT_CREATOR,
    INTENT_FACT,
    INTENT_MENU,
    INTENT_PICK,
    INTENT_SO_FAR,
    INTENT_SUMMARIZE,
    INTENT_VISUAL,
    SUBJECT_CARD,
    SUBJECT_FILM,
    SUBJECT_MENU,
    SUBJECT_NONE,
    SUBJECT_VIDEO,
    Subject,
    build,
    intent_of,
    render,
    subject_of,
)
from utubot.db import Database

VIDEO_ID = "abcdefghijk"
TITLE = "Some Scientists Say AI Will Never Outsmart Us"
USER = "owner"

OWNER_SNAPSHOT = {
    "screen": "browse",
    "focused": {
        "video_id": VIDEO_ID,
        "title": TITLE,
        "thumbnail": "https://i.ytimg.com/vi/abcdefghijk/hqdefault.jpg",
    },
    "visible": [
        {"video_id": VIDEO_ID, "title": TITLE},
        {"video_id": "zyxwvutsrqp", "title": "Another card"},
    ],
    "at": 1700000000,
}

OWNER_META = {
    "video_id": VIDEO_ID,
    "title": TITLE,
    "channel": "Sabine Hossenfelder",
    "channel_id": "UCabcdefghijklmnopqrstuv",
    "duration_s": 1260,
    "subscriber_count": 1_700_000,
    "upload_date": "20261104",
    "views": "1.2M views",
    "chapters": [{"title": "Intro", "start_s": 0.0}, {"title": "The argument", "start_s": 95.0}],
    "description": "A short look at why the argument fails.",
}


@pytest.fixture
def db():
    database = Database(":memory:")
    yield database
    database.close()


def _meta(db: Database, meta: dict) -> None:
    db.execute(
        "INSERT OR REPLACE INTO video_meta(video_id,json,fetched_at) VALUES(?,?,?)",
        [meta["video_id"], json.dumps(meta), 1.0],
    )


def _subscribed(db: Database, flag: bool) -> None:
    db.execute(
        "INSERT OR REPLACE INTO user_subscriptions(user,video_id,subscribed,updated_at) VALUES(?,?,?,?)",
        [USER, VIDEO_ID, int(flag), 1.0],
    )


def _pack(db: Database, state: dict, question: str, **kw):
    subject = subject_of(state)
    intent = intent_of(question, subject)
    return build(
        db,
        USER,
        state,
        intent,
        identity_max_chars=kw.pop("identity_max_chars", 1200),
        others_max_chars=kw.pop("others_max_chars", 800),
        **kw,
    )


def test_subject_of_player_is_the_playing_video():
    state = {"screen": "player", "video_id": VIDEO_ID, "title": TITLE, "position_s": 720.0}
    assert subject_of(state) == Subject(SUBJECT_VIDEO, "playing", VIDEO_ID, TITLE, 720.0)


def test_subject_of_browse_is_the_focused_card():
    assert subject_of(OWNER_SNAPSHOT) == Subject(SUBJECT_CARD, "focused", VIDEO_ID, TITLE)


@pytest.mark.parametrize("screen", ["channel", "search"])
def test_subject_of_channel_and_search_is_the_focused_card(screen):
    subject = subject_of({**OWNER_SNAPSHOT, "screen": screen})
    assert subject.kind == SUBJECT_CARD and subject.id == VIDEO_ID


def test_subject_of_film_uses_the_film_id_and_position():
    state = {
        "screen": "film",
        "film": {"id": "tt1234567", "name": "Show S01E02"},
        "position_s": 1200.0,
    }
    assert subject_of(state) == Subject(SUBJECT_FILM, "playing", "tt1234567", "Show S01E02", 1200.0)


@pytest.mark.parametrize("screen", ["settings", "other"])
def test_subject_of_menus(screen):
    assert subject_of({"screen": screen, "title": "Settings"}).kind == SUBJECT_MENU


@pytest.mark.parametrize("state", [None, {}, {"screen": "away"}, {"screen": "browse"}])
def test_subject_of_nothing_reported(state):
    assert subject_of(state).kind == SUBJECT_NONE


def test_subject_of_card_without_video_id_is_none():
    state = {"screen": "browse", "focused": {"title": TITLE}}
    assert subject_of(state).kind == SUBJECT_NONE


@pytest.mark.parametrize(
    "question",
    [
        "Just summarize",
        "summarize this",
        "Can you sum it up?",
        "What is this about?",
        "özetle",
        "bu ne hakkında",
    ],
)
def test_intent_summarize_english_and_turkish(question):
    assert intent_of(question, subject_of(OWNER_SNAPSHOT)) == INTENT_SUMMARIZE


@pytest.mark.parametrize(
    "question", ["What happened so far?", "catch me up", "şimdiye kadar ne oldu"]
)
def test_intent_so_far(question):
    assert intent_of(question, subject_of(OWNER_SNAPSHOT)) == INTENT_SO_FAR


@pytest.mark.parametrize(
    "question", ["Who makes this?", "who is the creator", "kanal kim", "kim bu kanal"]
)
def test_intent_creator_on_a_card(question):
    assert intent_of(question, subject_of(OWNER_SNAPSHOT)) == INTENT_CREATOR


def test_creator_question_on_player_is_not_creator_intent():
    subject = subject_of({"screen": "player", "video_id": VIDEO_ID})
    assert intent_of("who makes this?", subject) != INTENT_CREATOR


@pytest.mark.parametrize("question", ["Who is that?", "where is this", "kim bu", "nerede"])
def test_intent_visual(question):
    subject = subject_of({"screen": "player", "video_id": VIDEO_ID})
    assert intent_of(question, subject) == INTENT_VISUAL


@pytest.mark.parametrize(
    "question", ["Which of these is best?", "is this worth watching", "hangisi izlemeye değer"]
)
def test_intent_pick(question):
    assert intent_of(question, subject_of(OWNER_SNAPSHOT)) == INTENT_PICK


def test_intent_fact_for_other_questions():
    assert (
        intent_of("how long does the cooking part take?", subject_of(OWNER_SNAPSHOT)) == INTENT_FACT
    )


def test_empty_question_summarizes_a_card_and_menu_gets_menu_intent():
    assert intent_of("", subject_of(OWNER_SNAPSHOT)) == INTENT_SUMMARIZE
    assert intent_of(None, subject_of({"screen": "settings", "title": "Settings"})) == INTENT_MENU


def test_menu_subject_always_gets_menu_intent():
    subject = subject_of({"screen": "settings", "title": "Settings"})
    assert intent_of("Just summarize", subject) == INTENT_MENU


def test_owner_case_writer_text_has_creator_line_and_no_focused_card_line(db):
    _meta(db, OWNER_META)
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    text = render(pack, AUDIENCE_WRITER)
    assert pack.intent == INTENT_SUMMARIZE
    assert "Creator: Sabine Hossenfelder [youtube]" in text
    assert "Focused card:" not in text
    assert "Visible cards" not in text


def test_owner_case_fact_keys_and_sources(db):
    _meta(db, OWNER_META)
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    by_key = {f.key: f for f in pack.facts}
    assert by_key["title"].source == "tv_card"
    assert by_key["creator_name"].text == "Creator: Sabine Hossenfelder"
    assert by_key["creator_reach"].text == "Reach: about 1.7 million subscribers"
    assert by_key["length"].text == "Length: about 21 minutes"
    assert by_key["age"].text == "Uploaded: 2026-11-04"
    assert by_key["views"].text == "Views: 1.2M views"
    assert by_key["chapters"].text == "Chapters: 0:00 Intro; 1:35 The argument"
    assert "relation" not in by_key


def test_view_count_from_extract_meta_is_the_views_fact(db):
    from utubot.transcripts import extract_meta

    info = {
        "id": VIDEO_ID,
        "title": TITLE,
        "channel": "Sabine Hossenfelder",
        "duration": 1260,
        "view_count": 1_234_567,
        "upload_date": "20261104",
    }
    _meta(db, extract_meta(info))
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    by_key = {f.key: f for f in pack.facts}
    assert by_key["views"].text == "Views: about 1.2 million views"


def test_small_view_count_is_written_out(db):
    _meta(db, {**OWNER_META, "views": None, "view_count": 999})
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    by_key = {f.key: f for f in pack.facts}
    assert by_key["views"].text == "Views: 999 views"


def test_title_and_creator_survive_a_tight_budget(db):
    _meta(db, OWNER_META)
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize", identity_max_chars=120)
    keys = {f.key for f in pack.facts}
    assert {"title", "creator_name"} <= keys
    assert "description" not in keys
    assert sum(len(f.text) for f in pack.facts) <= 120


def test_budget_drops_lowest_ranked_first(db):
    _meta(db, OWNER_META)
    full = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    cut = _pack(db, OWNER_SNAPSHOT, "Just summarize", identity_max_chars=200)
    assert len(cut.facts) < len(full.facts)
    kept_ranks = [f.rank for f in cut.facts]
    assert kept_ranks == sorted(kept_ranks)
    assert max(kept_ranks) <= max(f.rank for f in full.facts)


def test_subscribed_flag_true_gives_relation_fact_for_writer_only(db):
    _meta(db, OWNER_META)
    _subscribed(db, True)
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    assert "You are subscribed to this channel [subscription]" in render(pack, AUDIENCE_WRITER)
    assert "You are subscribed" in render(pack, AUDIENCE_WATCHALONG)
    assert "subscribed" not in render(pack, "planner")
    assert "subscribed" not in render(pack, AUDIENCE_VISION)


def test_subscribed_flag_false_or_absent_says_nothing(db):
    _meta(db, OWNER_META)
    _subscribed(db, False)
    assert "subscribed" not in render(_pack(db, OWNER_SNAPSHOT, "Just summarize"), AUDIENCE_WRITER)
    db.execute("DELETE FROM user_subscriptions")
    assert "subscribed" not in render(_pack(db, OWNER_SNAPSHOT, "Just summarize"), AUDIENCE_WRITER)


def test_subscription_belongs_to_one_user(db):
    _meta(db, OWNER_META)
    _subscribed(db, True)
    pack = build(
        db,
        "someone-else",
        OWNER_SNAPSHOT,
        INTENT_SUMMARIZE,
        identity_max_chars=1200,
        others_max_chars=800,
    )
    assert not any(f.key == "relation" for f in pack.facts)


def test_tv_title_wins_over_meta_title_and_meta_is_optional(db):
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    text = render(pack, AUDIENCE_WRITER)
    assert f"Title: {TITLE} [tv_card]" in text
    assert "Creator:" not in text


def test_title_falls_back_to_meta_when_tv_gives_none(db):
    snapshot = {"screen": "browse", "focused": {"video_id": VIDEO_ID}}
    _meta(db, OWNER_META)
    pack = _pack(db, snapshot, "Just summarize")
    assert f"Title: {TITLE} [youtube]" in render(pack, AUDIENCE_WRITER)


def test_player_subject_renders_position_and_no_card_fact(db):
    state = {
        "screen": "player",
        "video_id": VIDEO_ID,
        "title": TITLE,
        "position_s": 720.0,
        "duration_s": 1260,
        "paused": True,
    }
    _meta(db, OWNER_META)
    text = render(_pack(db, state, "Summarize"), AUDIENCE_WRITER)
    assert "Position: 12:00 of 21:00 (paused) [screen]" in text
    assert "Subject: the video playing on the TV" in text


def test_search_query_is_a_fact_on_search_screen(db):
    state = {**OWNER_SNAPSHOT, "screen": "search", "query": "ai safety"}
    text = render(_pack(db, state, "What is this about?"), AUDIENCE_WRITER)
    assert "Search on screen: ai safety [screen]" in text


def test_others_only_for_pick_intent(db):
    assert _pack(db, OWNER_SNAPSHOT, "Just summarize").others == []
    picked = _pack(db, OWNER_SNAPSHOT, "Which of these is best?")
    assert [o["title"] for o in picked.others] == [TITLE, "Another card"]
    assert "Other visible videos: " in render(picked, AUDIENCE_WRITER)


def test_others_respect_their_budget(db):
    pack = _pack(db, OWNER_SNAPSHOT, "Which of these is best?", others_max_chars=len(TITLE))
    assert [o["title"] for o in pack.others] == [TITLE]


def test_gaps_are_rendered_for_every_reader(db):
    gaps = [{"what": "transcript", "reason": "this video has no captions"}]
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize", gaps=gaps)
    assert "Not available: transcript (this video has no captions)" in render(pack, AUDIENCE_WRITER)
    assert "Not available" in render(pack, "planner")


def test_body_only_for_text_audiences_and_heading_names_its_kind(db):
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    pack.body = {"kind": "transcript", "text": "The argument fails because...", "lang": "en"}
    writer = render(pack, AUDIENCE_WRITER)
    assert "Transcript of the whole video (en):\nThe argument fails because..." in writer
    assert "The argument fails" not in render(pack, AUDIENCE_VISION)
    pack.body = {"kind": "description", "text": "Short text", "lang": "en"}
    assert "Only the description is available" in render(pack, AUDIENCE_WRITER)


def test_planner_never_sees_private_facts(db):
    _meta(db, OWNER_META)
    _subscribed(db, True)
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    assert "subscribed" not in render(pack, "planner")


def test_render_rejects_unknown_audience(db):
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    with pytest.raises(ValueError):
        render(pack, "poster")


def test_build_rejects_unknown_intent(db):
    with pytest.raises(ValueError):
        build(db, USER, OWNER_SNAPSHOT, "invent", identity_max_chars=1200, others_max_chars=800)


def test_pack_to_json_round_trips_with_version(db):
    _meta(db, OWNER_META)
    pack = _pack(db, OWNER_SNAPSHOT, "Just summarize")
    data = json.loads(pack.to_json())
    assert data["version"] == contextpack.PACK_VERSION
    assert data["intent"] == INTENT_SUMMARIZE
    assert data["subject"]["id"] == VIDEO_ID
    assert {f["key"] for f in data["facts"]} >= {"title", "creator_name"}


def test_description_is_trimmed_and_whitespace_collapsed(db):
    meta = {**OWNER_META, "description": "line one\n\n  line two " + "x" * 2000}
    _meta(db, meta)
    fact = next(
        f for f in _pack(db, OWNER_SNAPSHOT, "Just summarize").facts if f.key == "description"
    )
    assert fact.text.startswith("Description: line one line two")
    assert len(fact.text) <= len("Description: ") + contextpack.DESCRIPTION_MAX_CHARS


def test_chapters_skip_malformed_entries(db):
    meta = {
        **OWNER_META,
        "chapters": [{"title": "Ok", "start_s": 5.0}, {"title": "bad"}, "junk", {"start_s": 9.0}],
    }
    _meta(db, meta)
    fact = next(f for f in _pack(db, OWNER_SNAPSHOT, "Just summarize").facts if f.key == "chapters")
    assert fact.text == "Chapters: 0:05 Ok"


def test_unknown_upload_date_is_not_shown(db):
    _meta(db, {**OWNER_META, "upload_date": "sometime", "published": None})
    assert not any(f.key == "age" for f in _pack(db, OWNER_SNAPSHOT, "Just summarize").facts)


def test_reach_wording_for_small_and_plain_counts():
    assert contextpack._reach_text(950) == "950 subscribers"
    assert contextpack._reach_text(12_500) == "about 12.5 thousand subscribers"
    assert contextpack._reach_text(1_000_000) == "about 1 million subscribers"


def test_length_wording_for_hours():
    assert contextpack._length_text(3900) == "about 1 hour 5 minutes"
    assert contextpack._length_text(3600) == "about 1 hour"
    assert contextpack._length_text(60) == "about 1 minute"


def test_pack_tunables_have_documented_defaults():
    from utubot.config import ResearchConfig

    cfg = ResearchConfig()
    assert cfg.pack_identity_max_chars == 1200
    assert cfg.pack_others_max_chars == 800
