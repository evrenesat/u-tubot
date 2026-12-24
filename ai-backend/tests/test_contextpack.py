"""The context pack: the owner's case (a focused card and "Just summarize"), the subjects, the intents and the text."""

from __future__ import annotations

from utubot.contextpack import (
    BODY_NONE,
    BODY_TRANSCRIPT,
    CHAPTERS_MAX,
    DESCRIPTION_MAX_CHARS,
    INTENT_CREATOR,
    INTENT_FACT,
    INTENT_MENU,
    INTENT_PICK,
    INTENT_SO_FAR,
    INTENT_SUMMARIZE,
    INTENT_VISUAL,
    INTENTS,
    OTHERS_MAX,
    PACK_VERSION,
    SUBJECT_CARD,
    SUBJECT_FILM,
    SUBJECT_MENU,
    SUBJECT_NONE,
    SUBJECT_VIDEO,
    Fact,
    build,
    intent_of,
    render,
    subject_of,
)

VIDEO_ID = "abcdefghijk"
TITLE = "Some Scientists Say AI Will Never Outsmart Us"
CREATOR = "Sabine Hossenfelder"
META = {
    "channel": CREATOR,
    "subscriber_count": 1_700_000,
    "duration_s": 600,
    "upload_date": "20261101",
}
TRANSCRIPT = "Sabine argues that the models do not plan, and shows the paper behind each claim."
BROWSE = {
    "screen": "browse",
    "focused": {"video_id": VIDEO_ID, "title": TITLE},
    "visible": [
        {"video_id": "zzzzzzzzzzz", "title": "A second video"},
        {"video_id": "yyyyyyyyyyy", "title": "A third video"},
    ],
}
PLAYER = {
    "screen": "player",
    "video_id": VIDEO_ID,
    "title": TITLE,
    "position_s": 720,
    "duration_s": 1800,
}
FILM = {
    "screen": "film",
    "film": {"id": "f9a8b7c6d5", "name": "Farscape"},
    "position_s": 1200,
}
SETTINGS = {"screen": "settings", "title": "Settings"}


def owner_pack(**kwargs):
    subject = subject_of(BROWSE)
    options = {"meta": META, "subscribed": True, "transcript": TRANSCRIPT}
    options.update(kwargs)
    return build(subject, intent_of("Just summarize", subject), **options)


def keys_of(pack) -> tuple[str, ...]:
    return tuple(fact.key for fact in pack.facts)


def fact_of(pack, key: str) -> Fact:
    return next(fact for fact in pack.facts if fact.key == key)


def test_the_owner_case_names_the_creator_and_uses_the_transcript():
    subject = subject_of(BROWSE)
    assert (subject.kind, subject.role, subject.id, subject.title) == (
        SUBJECT_CARD,
        "focused",
        VIDEO_ID,
        TITLE,
    )
    assert subject.position_s is None
    intent = intent_of("Just summarize", subject)
    assert intent == INTENT_SUMMARIZE
    pack = owner_pack(transcript=TRANSCRIPT)
    assert pack.version == PACK_VERSION
    assert pack.intent == INTENT_SUMMARIZE
    text = render(pack)
    assert f"Creator: {CREATOR}" in text
    assert "subscribers" in text
    assert "You: subscribed" in text
    assert TRANSCRIPT in text
    assert "Focused card:" not in text
    assert "Visible cards:" not in text
    assert text.index("Transcript of the whole video:") < text.index(TRANSCRIPT)


def test_the_intent_list_is_closed_and_every_intent_builds():
    cases = (
        ("Just summarize", BROWSE),
        ("", PLAYER),
        ("Who is that?", PLAYER),
        ("Who makes this?", BROWSE),
        ("Which of these is best?", BROWSE),
        ("What does this do?", SETTINGS),
        ("What is the airspeed of a swallow?", BROWSE),
    )
    for question, state in cases:
        subject = subject_of(state)
        intent = intent_of(question, subject)
        assert intent in INTENTS
        pack = build(
            subject,
            intent,
            meta=META,
            subscribed=True,
            transcript=TRANSCRIPT,
            visible=BROWSE["visible"],
        )
        assert pack.intent == intent
        assert pack.body.kind in (BODY_TRANSCRIPT, BODY_NONE)


def test_the_facts_keep_the_rank_order_of_the_plan():
    pack = owner_pack(transcript=TRANSCRIPT)
    assert keys_of(pack) == (
        "title",
        "creator_name",
        "relation",
        "creator_reach",
        "length",
        "age",
    )
    text = render(pack)
    lines = [line for line in text.splitlines() if line.startswith(("Title:", "Creator:", "You:"))]
    assert lines == [
        f"Title: {TITLE} [tv_card]",
        f"Creator: {CREATOR} [youtube]",
        "You: subscribed to this channel [subscription]",
    ]
    assert render(pack).index("You: subscribed") > render(pack).index(f"Creator: {CREATOR}")


def test_the_numbers_are_read_as_the_plan_shapes_them():
    pack = owner_pack(transcript=TRANSCRIPT)
    text = render(pack)
    assert "Reach: 1.7 million subscribers [youtube]" in text
    assert "Length: 10 minutes [youtube]" in text
    assert "Published: 2026-11-01 [youtube]" in text


def test_views_and_a_small_channel_carry_their_own_words():
    meta = {
        "channel": "A small channel",
        "subscriber_count": 8_400,
        "duration_s": 5_400,
        "view_count": 1_234_567,
    }
    pack = build(
        subject_of(BROWSE),
        INTENT_SUMMARIZE,
        meta=meta,
        subscribed=False,
        transcript=TRANSCRIPT,
    )
    text = render(pack)
    assert "Reach: 8.4 thousand subscribers" in text
    assert "Length: 1 hour 30 minutes" in text
    assert "Views: 1,234,567" in text
    assert "You:" not in text


def test_an_empty_question_on_the_player_asks_for_a_summary():
    subject = subject_of(PLAYER)
    assert (subject.kind, subject.role, subject.id, subject.position_s) == (
        SUBJECT_VIDEO,
        "playing",
        VIDEO_ID,
        720.0,
    )
    assert intent_of("", subject) == INTENT_SUMMARIZE
    assert intent_of("   ", subject) == INTENT_SUMMARIZE
    assert intent_of(None, subject) == INTENT_SUMMARIZE
    pack = build(subject, INTENT_SUMMARIZE, meta=META, subscribed=None, transcript=TRANSCRIPT)
    assert pack.body.kind == BODY_TRANSCRIPT
    assert pack.gaps == ()


def test_the_default_question_is_a_summary_and_never_a_request_for_a_picture():
    for state in (BROWSE, PLAYER, FILM):
        assert intent_of("What am I seeing?", subject_of(state)) == INTENT_SUMMARIZE
    assert intent_of("what am i seeing?", subject_of(SETTINGS)) == INTENT_MENU


def test_who_is_that_is_visual_only_while_something_plays():
    assert intent_of("Who is that?", subject_of(PLAYER)) == INTENT_VISUAL
    assert intent_of("where is this filmed?", subject_of(PLAYER)) == INTENT_VISUAL
    assert intent_of("Who is that?", subject_of(BROWSE)) == INTENT_FACT
    subject = subject_of(PLAYER)
    pack = build(subject, INTENT_VISUAL, meta=META, subscribed=None, transcript=TRANSCRIPT)
    assert pack.body.kind == BODY_NONE
    assert pack.gaps == ()
    assert "could not be read" not in render(pack)


def test_visual_patterns_cover_contractions_and_research_shapes():
    """The visual patterns match research.VISUAL_RE: contractions, past tense, and more."""
    player = subject_of(PLAYER)
    # contractions: who's, what's, where's
    assert intent_of("who's that?", player) == INTENT_VISUAL
    assert intent_of("what's this?", player) == INTENT_VISUAL
    assert intent_of("where's this filmed?", player) == INTENT_VISUAL
    # past tense: where was
    assert intent_of("where was this filmed?", player) == INTENT_VISUAL
    # additional patterns from research.py
    assert intent_of("which film is this?", player) == INTENT_VISUAL
    assert intent_of("identify this person", player) == INTENT_VISUAL
    assert intent_of("what is happening here?", player) == INTENT_VISUAL
    assert (
        intent_of("what am I seeing?", subject_of(BROWSE)) == INTENT_SUMMARIZE
    )  # default question, not visual


def test_turkish_visual_questions_beat_creator_when_playing():
    """Turkish 'kim bu' and similar are visual on a playing subject, not creator."""
    player = subject_of(PLAYER)
    browse = subject_of(BROWSE)
    # kim bu / bu kim are visual when something plays (VISUAL_RE checked before CREATOR_RE)
    assert intent_of("kim bu?", player) == INTENT_VISUAL
    assert intent_of("bu kim?", player) == INTENT_VISUAL
    assert intent_of("bu ne?", player) == INTENT_VISUAL
    assert intent_of("nerede?", player) == INTENT_VISUAL
    # but creator questions still work when not playing or clearly about the channel
    assert intent_of("Bu kanalı kim yapıyor?", browse) == INTENT_CREATOR
    assert (
        intent_of("kim bu?", browse) == INTENT_CREATOR
    )  # not playing, so CREATOR_RE matches "kim"


def test_who_makes_this_is_a_creator_question_and_gets_the_transcript():
    subject = subject_of(BROWSE)
    assert intent_of("Who makes this channel?", subject) == INTENT_CREATOR
    assert intent_of("Who made this?", subject) == INTENT_CREATOR
    pack = build(subject, INTENT_CREATOR, meta=META, subscribed=None, transcript=TRANSCRIPT)
    assert pack.body.kind == BODY_TRANSCRIPT
    assert TRANSCRIPT in render(pack)


def test_turkish_questions_are_read_too():
    subject = subject_of(BROWSE)
    assert intent_of("Özetle", subject) == INTENT_SUMMARIZE
    assert intent_of("Şimdiye kadar ne oldu?", subject) == INTENT_SO_FAR
    assert intent_of("Bu kanalı kim yapıyor?", subject) == INTENT_CREATOR
    assert intent_of("Bu video neden bu kadar konuşuluyor?", subject) == INTENT_FACT


def test_a_settings_screen_is_a_menu_and_asks_nothing_of_the_video():
    subject = subject_of(SETTINGS)
    assert (subject.kind, subject.id, subject.title) == (SUBJECT_MENU, None, "Settings")
    assert intent_of("", subject) == INTENT_MENU
    assert intent_of("What does this do?", subject) == INTENT_MENU
    assert intent_of("Just summarize", subject) == INTENT_MENU
    pack = build(subject, INTENT_MENU, meta=META, subscribed=True, transcript=TRANSCRIPT)
    assert keys_of(pack) == ("title",)
    assert pack.body.kind == BODY_NONE
    assert pack.gaps == ()
    assert render(pack) == "Title: Settings [screen]"


def test_a_screen_that_reports_nothing_has_no_subject():
    for state in ({}, None, {"screen": "away"}, {"screen": "browse"}, {"screen": "player"}):
        assert subject_of(state).kind == SUBJECT_NONE
    subject = subject_of({})
    assert intent_of("Just summarize", subject) == INTENT_SUMMARIZE
    assert intent_of("What is the airspeed of a swallow?", subject) == INTENT_FACT


def test_a_film_screen_is_a_playing_film():
    subject = subject_of(FILM)
    assert (subject.kind, subject.role, subject.id, subject.title, subject.position_s) == (
        SUBJECT_FILM,
        "playing",
        "f9a8b7c6d5",
        "Farscape",
        1200.0,
    )
    assert intent_of("What happened so far?", subject) == INTENT_SO_FAR


def test_a_channel_and_a_search_screen_give_a_focused_card():
    for state in (
        {"screen": "channel", "focused": {"video_id": VIDEO_ID, "title": TITLE}},
        {"screen": "search", "query": "ai", "focused": {"video_id": VIDEO_ID, "title": TITLE}},
    ):
        subject = subject_of(state)
        assert (subject.kind, subject.role, subject.id) == (SUBJECT_CARD, "focused", VIDEO_ID)
        assert intent_of("Just summarize", subject) == INTENT_SUMMARIZE


def test_a_video_without_a_transcript_says_so_and_invents_nothing():
    subject = subject_of(BROWSE)
    pack = build(subject, INTENT_SUMMARIZE, meta=META, subscribed=True, transcript=None)
    assert pack.body.kind == BODY_NONE
    assert pack.gaps == ({"what": "transcript", "reason": "not available"},)
    text = render(pack)
    assert "The video itself could not be read (not available)." in text
    assert "Transcript of the whole video:" not in text
    assert TRANSCRIPT not in text
    assert f"Creator: {CREATOR}" in text


def test_an_empty_transcript_is_the_same_as_none():
    subject = subject_of(BROWSE)
    pack = build(subject, INTENT_SUMMARIZE, meta=META, subscribed=None, transcript="   ")
    assert pack.body.kind == BODY_NONE
    assert len(pack.gaps) == 1


def test_a_missing_subscription_flag_adds_no_you_line():
    pack = owner_pack(subscribed=None, transcript=TRANSCRIPT)
    assert "You:" not in render(pack)
    assert pack.private_texts() == ()
    assert not any(fact.private for fact in pack.facts)


def test_only_the_relation_is_private():
    pack = owner_pack(transcript=TRANSCRIPT)
    assert pack.private_texts() == ("subscribed to this channel",)
    assert [fact.key for fact in pack.facts if fact.private] == ["relation"]
    assert fact_of(pack, "relation").source == "subscription"


def test_chapters_and_description_keep_their_caps():
    chapters = [
        {"start_s": index * 60, "title": f"Part {index}"} for index in range(CHAPTERS_MAX + 5)
    ]
    meta = dict(META, chapters=chapters, description="word " * 400, language="en")
    pack = build(subject_of(BROWSE), INTENT_SUMMARIZE, meta=meta, subscribed=None)
    assert len(fact_of(pack, "chapters").text.split("; ")) == CHAPTERS_MAX
    assert fact_of(pack, "chapters").text.startswith("0:00 Part 0; 1:00 Part 1;")
    assert len(fact_of(pack, "description").text) == DESCRIPTION_MAX_CHARS
    assert pack.body.lang is None


def test_the_transcript_body_carries_its_language():
    meta = dict(META, language="en")
    pack = build(
        subject_of(BROWSE), INTENT_SUMMARIZE, meta=meta, subscribed=None, transcript=TRANSCRIPT
    )
    assert (pack.body.kind, pack.body.lang, pack.body.source) == (
        BODY_TRANSCRIPT,
        "en",
        "transcript",
    )
    assert pack.body.covers_s is None


def test_a_pick_question_lists_the_visible_titles_and_caps_them():
    visible = [
        {"video_id": f"id{index}", "title": f"Video {index}"} for index in range(OTHERS_MAX + 5)
    ]
    subject = subject_of(BROWSE)
    pack = build(
        subject, INTENT_PICK, meta=META, subscribed=True, transcript=TRANSCRIPT, visible=visible
    )
    assert len(pack.others) == OTHERS_MAX
    assert all(list(other) == ["title"] for other in pack.others)
    assert pack.body.kind == BODY_NONE
    assert pack.gaps == ()
    text = render(pack)
    assert "Other visible videos:" in text
    assert "- Video 0" in text
    assert "- Video 9" in text
    assert "- Video 10" not in text
    assert TRANSCRIPT not in text


def test_a_pack_without_values_carries_only_the_title():
    subject = subject_of(BROWSE)
    pack = build(subject, INTENT_SUMMARIZE, meta=None, subscribed=None, transcript=None)
    assert keys_of(pack) == ("title",)
    assert fact_of(pack, "title").text == TITLE
    assert pack.others == ()
    assert pack.gaps == ({"what": "transcript", "reason": "not available"},)


def test_a_meta_title_stands_in_when_the_screen_gives_none():
    subject = subject_of({"screen": "browse", "focused": {"video_id": VIDEO_ID}})
    pack = build(
        subject,
        INTENT_SUMMARIZE,
        meta=dict(META, title="The real title"),
        subscribed=None,
        transcript=None,
    )
    assert fact_of(pack, "title").text == "The real title"
    assert render(pack).startswith("Title: The real title [youtube]")


def test_a_broken_upload_date_and_chapters_stay_out_of_the_pack():
    meta = dict(META, upload_date="not a date", chapters="no list", view_count="many")
    pack = build(subject_of(BROWSE), INTENT_SUMMARIZE, meta=meta, subscribed=None, transcript=None)
    assert keys_of(pack) == ("title", "creator_name", "creator_reach", "length")


def test_reach_rounds_999999_to_million_not_thousand():
    """A channel with 999,999 subscribers is '1 million', not '1000 thousand'."""
    meta = dict(META, subscriber_count=999_999)
    pack = build(subject_of(BROWSE), INTENT_SUMMARIZE, meta=meta, subscribed=None)
    text = render(pack)
    assert "Reach: 1 million subscribers" in text
    assert "1000 thousand" not in text


def test_reach_keeps_small_counts_as_is():
    """Counts below 1000 stay as exact numbers."""
    meta = dict(META, subscriber_count=999)
    pack = build(subject_of(BROWSE), INTENT_SUMMARIZE, meta=meta, subscribed=None)
    text = render(pack)
    assert "Reach: 999 subscribers" in text


def test_reach_handles_boundary_cases():
    """Test the million boundary and nearby values."""
    # just under a million rounds up to million
    meta1 = dict(META, subscriber_count=950_000)
    pack1 = build(subject_of(BROWSE), INTENT_SUMMARIZE, meta=meta1, subscribed=None)
    assert "Reach: 950 thousand subscribers" in render(pack1)

    # exactly a million
    meta2 = dict(META, subscriber_count=1_000_000)
    pack2 = build(subject_of(BROWSE), INTENT_SUMMARIZE, meta=meta2, subscribed=None)
    assert "Reach: 1 million subscribers" in render(pack2)

    # 1.5 million
    meta3 = dict(META, subscriber_count=1_500_000)
    pack3 = build(subject_of(BROWSE), INTENT_SUMMARIZE, meta=meta3, subscribed=None)
    assert "Reach: 1.5 million subscribers" in render(pack3)
