"""The claim step of "challenge this video" (row E1): the model is scripted, so what is checked here is what code keeps
of its answer — opinions and predictions out, an invented quote and its time cleared, the cap held and counted, the
viewer's statement driving the prompt, and a reply that is not a claim list refused. No model, no YouTube."""

from __future__ import annotations

from typing import Any

import pytest

from utubot.challenge import extract_claims
from utubot.config import Config

TRANSCRIPT = "\n".join(
    [
        "[00:04] the lighthouse was built in 1882 by the harbour board",
        "[01:12] the tower stands 62 metres above the water",
        "[02:30] I think the paint will last another decade",
    ]
)
TITLE = "The old lighthouse"
CHANNEL = "Harbour Stories"


class FakeLLM:
    """The model: one scripted answer, and the messages it was asked with."""

    def __init__(self, reply: Any) -> None:
        self.reply = reply
        self.messages: list[dict[str, Any]] = []
        self.calls = 0

    async def chat_json(self, task, messages, **kw) -> Any:
        self.calls += 1
        self.messages = list(messages)
        return self.reply


def fact(text: str, *, ts: str = "00:04", quote: str | None = None, **kw: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {
        "text": text,
        "kind": "fact",
        "ts": ts,
        "quote": quote if quote is not None else "the lighthouse was built in 1882",
        "queries": [f"who built {text}", f"{text} is false"],
        "bears_on_statement": False,
    }
    entry.update(kw)
    return entry


def reply(*claims: dict[str, Any], video_silent: bool = False) -> dict[str, Any]:
    return {"claims": list(claims), "video_silent": video_silent}


async def claims_for(llm: FakeLLM, **kw: Any):
    asked = {"transcript": TRANSCRIPT, "title": TITLE, "channel": CHANNEL}
    asked.update(kw)
    return await extract_claims(llm, Config(), **asked)


async def test_opinions_and_predictions_are_dropped():
    llm = FakeLLM(
        reply(
            fact("the lighthouse was built in 1882"),
            fact("the paint is the best colour", kind="opinion"),
            fact("the tower will stand for a century", kind="prediction"),
        )
    )
    result = await claims_for(llm)
    assert [claim.text for claim in result.claims] == ["the lighthouse was built in 1882"]
    assert result.left_out == 0


async def test_an_invented_quote_is_cleared_with_its_time():
    llm = FakeLLM(
        reply(
            fact("the lighthouse was built in 1882", ts="00:04", quote="the keeper rowed out daily")
        )
    )
    result = await claims_for(llm)
    assert len(result.claims) == 1
    assert result.claims[0].quote is None and result.claims[0].ts is None


async def test_the_cap_is_held_and_left_out_is_counted():
    llm = FakeLLM(reply(*(fact(f"the tower fact {i}") for i in range(9))))
    cfg = Config()
    cfg.research.challenge_max_claims = 3
    result = await extract_claims(llm, cfg, transcript=TRANSCRIPT, title=TITLE, channel=CHANNEL)
    assert [claim.id for claim in result.claims] == [1, 2, 3]
    assert [claim.text for claim in result.claims] == [
        "the tower fact 0",
        "the tower fact 1",
        "the tower fact 2",
    ]
    assert result.left_out == 6


async def test_a_statement_that_differs_from_the_title_drives_the_prompt():
    statement = "the moon is made of cheese"
    llm = FakeLLM(
        reply(
            fact(
                statement,
                ts="01:12",
                quote="the tower stands 62 metres above the water",
                bears_on_statement=True,
            )
        )
    )
    result = await claims_for(llm, statement=statement, title="Cheese facts")
    system, user = llm.messages[0]["content"], llm.messages[1]["content"]
    assert statement in user and "Cheese facts" in user
    assert "follows the statement" in system
    assert [claim.text for claim in result.claims] == [statement]
    assert result.claims[0].bears_on_statement is True
    assert result.claims[0].ts == 72.0


async def test_a_statement_the_video_never_mentions_is_silent():
    scripted = reply(video_silent=True)
    said = await claims_for(FakeLLM(scripted), statement="the moon is made of cheese")
    assert said.video_silent is True and said.claims == ()
    quiet = await claims_for(FakeLLM(scripted))
    assert quiet.video_silent is False


async def test_a_bad_reply_raises():
    for bad in ([], {"claims": "none"}, {"video_silent": True}, None):
        with pytest.raises(ValueError, match="claims output is not valid"):
            await claims_for(FakeLLM(bad))
