"""The intent gate: a voice question that is accidental or partial is held, never answered or spoken.

Rules first, with no model: empty text, filler and greetings, the wake phrase alone, speech-engine filler on silence,
and texts shorter than `[intent] min_words` that do not start with a question word or a command verb. A text the rules
do not decide and that has at most `judge_max_words` words gets one call to the fast tier. A failed or timed-out
judgement counts as clear: an outage never blocks a real question. Only the verdict's reason code is logged or counted,
never the text. `ai/CONTRACT.md` ("Intent gate") and `docs/server.md` describe the wire.
"""

from __future__ import annotations

import asyncio
import json
import logging
import re
import time
from dataclasses import dataclass
from typing import Any

from .config import Config, IntentConfig
from .llm import INTERACTIVE, LLMTask

log = logging.getLogger("utubot.intent")

CLEAR = "clear"
UNCLEAR = "unclear"
ACCIDENTAL = "accidental"
KINDS = (CLEAR, UNCLEAR, ACCIDENTAL)
GATED_SOURCES = ("voice", "listen")

R_EMPTY = "empty"
R_WAKE = "wake"
R_FILLER = "filler"
R_LONG = "long"
R_QUESTION = "question-start"
R_SHORT = "short"
R_JUDGE_CLEAR = "judge-clear"
R_JUDGE_UNCLEAR = "judge-unclear"
R_JUDGE_TIMEOUT = "judge-timeout"
R_JUDGE_ERROR = "judge-error"

WAKE_PHRASES = (("hey", "jarvis"), ("ok", "jarvis"), ("okay", "jarvis"), ("jarvis",))
FILLER = frozenset(
    {
        "thank you",
        "thanks",
        "thanks for watching",
        "thank you for watching",
        "you",
        "bye",
        "bye bye",
        "goodbye",
        "okay",
        "ok",
        "yes",
        "yeah",
        "yep",
        "no",
        "nope",
        "hmm",
        "hm",
        "uh",
        "um",
        "oh",
        "ah",
        "hi",
        "hello",
        "hey",
        "good morning",
        "good night",
        "sure",
        "right",
        "teşekkürler",
        "teşekkür ederim",
        "evet",
        "hayır",
        "tamam",
        "merhaba",
        "selam",
        "güle güle",
    }
)
WORD_RE = re.compile(r"[^\W_]+(?:'[^\W_]+)*")
TITLE_MAX_CHARS = 120

JUDGE_SYSTEM = (
    "You decide whether one line of speech heard next to a TV is a complete, clear question or command meant for the "
    "TV assistant. Answer false for a fragment, a cut-off sentence, a stray phrase, or speech that is not meant for the "
    "assistant. The screen kind and title are context only, to understand what 'this' or 'he' refers to. "
    'Reply with JSON only: {"clear": true or false, "why": "a few words"}.\n\n'
    "Clear (8 examples):\n"
    '- "who is that?"\n'
    '- "where was this filmed"\n'
    '- "play the next episode"\n'
    '- "is this story true"\n'
    '- "summarize what they just said"\n'
    '- "what year did this come out"\n'
    '- "who is he"\n'
    '- "turn the subtitles off please"\n\n'
    "Unclear (8 examples):\n"
    '- "the weather"\n'
    '- "my friend and"\n'
    '- "so I was thinking that we"\n'
    '- "oh and the blue one"\n'
    '- "in the kitchen with"\n'
    '- "and then he went to the"\n'
    '- "no no not that"\n'
    '- "and about the"\n'
)


@dataclass(frozen=True)
class Verdict:
    kind: str
    reason: str

    @property
    def clear(self) -> bool:
        return self.kind == CLEAR


def words_of(text: str) -> list[str]:
    return WORD_RE.findall(text.replace("İ", "i").lower())


def rules(text: str, cfg: IntentConfig) -> Verdict | None:
    """The verdict the rules decide, or None when the judgement must decide."""
    words = words_of(text)
    if not words:
        return Verdict(ACCIDENTAL, R_EMPTY)
    for wake in WAKE_PHRASES:
        if tuple(words[: len(wake)]) == wake:
            words = words[len(wake) :]
            break
    if not words:
        return Verdict(ACCIDENTAL, R_WAKE)
    if " ".join(words) in FILLER:
        return Verdict(ACCIDENTAL, R_FILLER)
    if len(words) > cfg.judge_max_words:
        return Verdict(CLEAR, R_LONG)
    if len(words) < cfg.min_words:
        starts = set(cfg.question_words) | set(cfg.command_verbs)
        if len(words) >= 2 and words[0] in starts:
            return Verdict(CLEAR, R_QUESTION)
        return Verdict(UNCLEAR, R_SHORT)
    return None


async def held_by_gate(
    svc: Any, user: str, body: dict[str, Any], text: str, device: str | None
) -> dict[str, Any] | None:
    """The gate for a voice question (`source` voice or listen, no `force`): the held answer, else None."""
    if body.get("source") not in GATED_SOURCES or body.get("force") is True:
        return None
    latest = svc.screens.latest(user, device)
    state = (latest or {}).get("state") or {}
    verdict = await svc.intent.judge(
        text, {"screen": state.get("screen"), "title": state.get("title")}
    )
    if verdict.clear:
        return None
    return {"held": True, "text": text, "reason": verdict.reason}


class IntentGate:
    """Holds the rules, the one judgement call and the verdict counters (`intent_verdicts`)."""

    def __init__(self, cfg: Config, db, llm, clock=time.time):
        self.cfg, self.db, self.llm, self.clock = cfg, db, llm, clock

    @property
    def conf(self) -> IntentConfig:
        return self.cfg.intent

    async def judge(self, text: str, screen_context: dict[str, Any] | None = None) -> Verdict:
        """The verdict for a voice text. Counted and logged by reason code; the text is neither."""
        conf = self.conf
        if not conf.enabled:
            return Verdict(CLEAR, R_JUDGE_CLEAR)
        verdict = rules(text, conf)
        if verdict is None:
            verdict = await self._model(text, screen_context or {})
        self.record(verdict)
        return verdict

    async def _model(self, text: str, context: dict[str, Any]) -> Verdict:
        conf = self.conf
        title = str(context.get("title") or "")[:TITLE_MAX_CHARS]
        screen = str(context.get("screen") or "none")[:40]
        messages = [
            {"role": "system", "content": JUDGE_SYSTEM},
            {
                "role": "user",
                "content": json.dumps(
                    {"text": text, "screen": screen, "title": title}, ensure_ascii=False
                ),
            },
        ]
        task = LLMTask(model=conf.judge_tier, reasoning_effort="none", max_tokens=200)
        try:
            data = await asyncio.wait_for(
                self.llm.chat_json(
                    task, messages, priority=INTERACTIVE, deadline_s=conf.judge_timeout_s
                ),
                timeout=conf.judge_timeout_s,
            )
        except TimeoutError:
            log.warning("intent judge timed out reason=%s", R_JUDGE_TIMEOUT)
            return Verdict(CLEAR, R_JUDGE_TIMEOUT)
        except Exception:
            log.warning("intent judge failed reason=%s", R_JUDGE_ERROR)
            return Verdict(CLEAR, R_JUDGE_ERROR)
        if not isinstance(data, dict) or not isinstance(data.get("clear"), bool):
            log.warning("intent judge failed reason=%s", R_JUDGE_ERROR)
            return Verdict(CLEAR, R_JUDGE_ERROR)
        if data["clear"]:
            return Verdict(CLEAR, R_JUDGE_CLEAR)
        return Verdict(UNCLEAR, R_JUDGE_UNCLEAR)

    def record(self, verdict: Verdict) -> None:
        day = time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        if verdict.kind != CLEAR:
            log.info("intent held kind=%s reason=%s", verdict.kind, verdict.reason)
        self.db.execute(
            "INSERT INTO intent_verdicts(day,kind,reason,n) VALUES(?,?,?,1)"
            " ON CONFLICT(day,kind,reason) DO UPDATE SET n=n+1",
            [day, verdict.kind, verdict.reason],
        )

    def counts(self, days: int = 7) -> list[dict[str, Any]]:
        since = time.strftime("%Y-%m-%d", time.gmtime(self.clock() - days * 86400))
        rows = self.db.all(
            "SELECT day,kind,reason,n FROM intent_verdicts WHERE day>=? ORDER BY day DESC, kind, reason",
            [since],
        )
        return [dict(row) for row in rows]
