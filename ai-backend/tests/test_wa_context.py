"""The context store and its single reader: what a persona may be told is decided by `knows_until_s` alone."""

from __future__ import annotations

import pytest

from utubot.db import Database
from utubot.watchalong.context import KIND_CAPTION, KIND_DIGEST, KIND_SCENE, ContextStore, line_of


@pytest.fixture
def ctx(tmp_path):
    return ContextStore(Database(tmp_path / "t.db"))


def test_visible_returns_only_rows_the_viewer_has_lived_through(ctx):
    ctx.add("video:a", KIND_CAPTION, 0, 5, "one", source="captions")
    ctx.add("video:a", KIND_CAPTION, 5, 10, "two", source="captions")
    ctx.add("video:a", KIND_CAPTION, 10, 15, "three", source="captions")
    assert [i.text for i in ctx.visible("video:a", 10)] == ["one", "two"]
    assert [i.text for i in ctx.visible("video:a", 9.9)] == ["one"]
    assert ctx.visible("video:a", 0) == []
    assert ctx.visible("video:other", 100) == []


def test_a_row_never_knows_less_than_the_part_it_describes(ctx):
    ctx.add("video:a", KIND_DIGEST, 0, 90, "summary", knows_until_s=10, source="prewatch")
    assert ctx.visible("video:a", 50) == []
    assert [i.text for i in ctx.visible("video:a", 90)] == ["summary"]


def test_a_digest_knows_until_the_end_of_its_chunk_and_is_hidden_before(ctx):
    ctx.add("video:a", KIND_DIGEST, 480, 570, "Minute eight: ZEBRA", source="prewatch")
    assert ctx.visible("video:a", 120, kinds=[KIND_DIGEST]) == []
    assert ctx.visible("video:a", 570, kinds=[KIND_DIGEST])


def test_skipped_parts_are_left_out_and_rows_are_kept_once(ctx):
    for i in range(6):
        ctx.add("video:a", KIND_CAPTION, i * 10, i * 10 + 5, f"line {i}", source="captions")
    assert ctx.add("video:a", KIND_CAPTION, 0, 5, "again", source="captions") is False
    got = ctx.visible("video:a", 100, skipped=[(10, 40)])
    assert [i.text for i in got] == ["line 0", "line 4", "line 5"]


def test_kinds_since_and_empty_text(ctx):
    ctx.add("video:a", KIND_CAPTION, 0, 5, "spoken", source="captions")
    ctx.add("video:a", KIND_SCENE, 20, 20, "a picture", source="frame")
    ctx.add("video:a", KIND_CAPTION, 30, 35, "later", source="captions")
    assert ctx.add("video:a", KIND_CAPTION, 40, 45, "   ", source="captions") is False
    assert [i.text for i in ctx.visible("video:a", 100, kinds=[KIND_SCENE])] == ["a picture"]
    assert [i.text for i in ctx.visible("video:a", 100, since_s=25)] == ["later"]
    with pytest.raises(ValueError):
        ctx.add("video:a", "secret", 0, 1, "x")


def test_existence_and_last_end_return_no_text(ctx):
    ctx.add("video:a", KIND_DIGEST, 0, 90, "s", source="prewatch")
    assert ctx.has("video:a", KIND_DIGEST, 0, "prewatch") and not ctx.has(
        "video:a", KIND_DIGEST, 90, "prewatch"
    )
    assert ctx.last_end("video:a", KIND_DIGEST, "prewatch") == 90


def test_log_lines_say_what_they_are(ctx):
    ctx.add("video:a", KIND_CAPTION, 65, 70, "hello", source="captions")
    ctx.add("video:a", KIND_SCENE, 65, 65, "a desk", source="frame")
    lines = [line_of(i) for i in ctx.visible("video:a", 100)]
    assert lines == ["[1:05] hello", "[1:05] (on screen) a desk"]
