"""The append-only prefix of the live strategy: each prompt extends the last one, and only an epoch may rewrite it."""

from __future__ import annotations

from tests.wa_helpers import LOW, VIDEO, captions, cfg, stage, talk  # noqa: F401
from utubot.watchalong.prefix import BOUNDARY, Prefix


def test_fifty_appends_each_extend_the_last_prefix():
    prefix = Prefix("system words", 4.0, 100_000)
    previous = prefix.prefix_text()
    for i in range(50):
        prefix.append(float(i), f"[0:{i:02d}] line {i}")
        now = prefix.prefix_text()
        assert now.startswith(previous) and len(now) > len(previous)
        previous = now


def test_a_rendered_prompt_puts_the_changing_tail_after_the_boundary():
    prefix = Prefix("system words", 4.0, 100_000)
    prefix.append(1.0, "[0:01] hello")
    first = prefix.render("tail one")
    prefix.append(2.0, "[0:02] again")
    second = prefix.render("tail two")
    assert first[0] == second[0]
    head_one, tail_one = first[1]["content"].split(BOUNDARY)
    head_two, tail_two = second[1]["content"].split(BOUNDARY)
    assert head_two.startswith(head_one) and (tail_one, tail_two) == ("tail one", "tail two")


def test_roll_replaces_the_old_lines_once_and_keeps_the_last_minutes():
    prefix = Prefix("s", 4.0, 100)
    assert not prefix.full()
    for i in range(10):
        prefix.append(i * 60.0, f"line {i}")
    assert prefix.older_than(600.0, 180.0) == [(i * 60.0, f"line {i}") for i in range(7)]
    assert prefix.roll("they talked", 600.0, 180.0) == 2
    assert [t for _, t in prefix.entries][1:] == ["line 7", "line 8", "line 9"]
    assert "they talked" in prefix.entries[0][1]


async def test_over_fifty_ticks_of_a_session_the_prefix_only_grows(env, stage):
    captions(env, VIDEO, talk(0, 100, step=6, length=2))
    stage.script.replies["decision"] = [LOW]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    previous = ""
    for _ in range(55):
        await stage.play(stage.current + 5)
        now = stage.session().prefix.prefix_text()
        assert now.startswith(previous)
        previous = now
    assert len(stage.script.of("decision")) > 5
    epochs = {
        r["prefix_epoch"]
        for r in env.svc.db.all("SELECT prefix_epoch FROM role_calls WHERE purpose='decision'")
    }
    assert epochs == {1}


async def test_a_full_log_starts_a_new_epoch_and_that_is_the_only_rewrite(env, stage):
    env.svc.cfg.watchalong.prefix_max_tokens = 1000
    env.svc.cfg.watchalong.epoch_keep_s = 60
    captions(env, VIDEO, talk(0, 120, step=6, length=2))
    stage.script.replies["decision"] = [LOW]
    await stage.tv(position=0)
    await stage.start(depth="listen", strategy="live")
    seen = []
    for _ in range(80):
        await stage.play(stage.current + 5)
        seen.append((stage.session().prefix.epoch, stage.session().prefix.prefix_text()))
    breaks = 0
    for (e1, t1), (e2, t2) in zip(seen, seen[1:], strict=False):
        assert e2 >= e1
        if e2 == e1:
            assert t2.startswith(t1)
        elif not t2.startswith(t1):
            breaks += 1
    epochs = sorted({e for e, _ in seen})
    assert len(epochs) >= 2 and breaks == len(epochs) - 1
    recorded = {
        r["prefix_epoch"]
        for r in env.svc.db.all("SELECT prefix_epoch FROM role_calls WHERE purpose='decision'")
    }
    assert recorded == set(epochs) or recorded <= set(epochs) and len(recorded) >= 2
    assert stage.script.of("compact")  # the dropped part was summed up once per epoch
