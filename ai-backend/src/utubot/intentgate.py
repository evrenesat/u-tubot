"""The intent gate: a voice question that is accidental or partial is held, never answered or spoken.

Rules first, with no model: empty text, filler and greetings, the wake phrase alone, speech-engine filler on silence,
a text that starts with a question word or a command verb (or ends with a question mark) and has `min_words` words is clear,
and texts shorter than `[intent] min_words` are held. A text the rules do not decide and that has at most `judge_max_words`
words gets one call to the fast tier, and the judge holds only a short text (at most `judge_hold_max_words`) with no
question or command cue. A failed or timed-out judgement counts as clear: an outage never blocks a real question. Only the verdict's reason code is logged or counted,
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
R_QUESTION_MARK = "question-mark"
R_SHORT = "short"
R_JUDGE_CLEAR = "judge-clear"
R_JUDGE_UNCLEAR = "judge-unclear"
R_JUDGE_TIMEOUT = "judge-timeout"
R_JUDGE_ERROR = "judge-error"
R_TV_AUDIO = "tv_audio_suspect"
TV_AUDIO_HELD = "That sounded like the show. Tap to ask it anyway"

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


def body_words(text: str) -> list[str]:
    """The words of a text with a leading wake phrase removed."""
    words = words_of(text)
    for wake in WAKE_PHRASES:
        if tuple(words[: len(wake)]) == wake:
            return words[len(wake) :]
    return words


def start_of(words: list[str], cfg: IntentConfig) -> str:
    """`question`, `command` or `other`: what the text starts with (the log's `start=`)."""
    if not words:
        return "other"
    if words[0] in cfg.question_words:
        return "question"
    if words[0] in cfg.command_verbs:
        return "command"
    return "other"


def rules(text: str, cfg: IntentConfig) -> Verdict | None:
    """The verdict the rules decide, or None when the judgement must decide."""
    if not words_of(text):
        return Verdict(ACCIDENTAL, R_EMPTY)
    words = body_words(text)
    if not words:
        return Verdict(ACCIDENTAL, R_WAKE)
    if " ".join(words) in FILLER:
        return Verdict(ACCIDENTAL, R_FILLER)
    if len(words) >= cfg.min_words and start_of(words, cfg) != "other":
        return Verdict(CLEAR, R_QUESTION)
    if len(words) >= cfg.min_words and text.strip().endswith("?"):
        return Verdict(CLEAR, R_QUESTION_MARK)
    if len(words) > cfg.judge_max_words:
        return Verdict(CLEAR, R_LONG)
    if len(words) < cfg.min_words:
        if len(words) >= 2 and start_of(words, cfg) != "other":
            return Verdict(CLEAR, R_QUESTION)
        return Verdict(UNCLEAR, R_SHORT)
    return None


def has_cue(words: list[str], cfg: IntentConfig) -> bool:
    """A question word or a command verb anywhere in the text: the judge may not hold such a text."""
    return any(w in cfg.question_words or w in cfg.command_verbs for w in words)


def tv_reference(state: dict[str, Any], cfg: IntentConfig, transcript: Any = None) -> list[str]:
    """The words the TV's own audio gave near the position: the reported subtitle lines (`film.subtitles_near`) and the
    video's stored transcript segments, both within `tv_audio_window_s` of the position."""
    position = state.get("position_s")
    if not isinstance(position, int | float) or state.get("screen") != "player":
        return []
    film = state.get("film") or {}
    low, high = position - cfg.tv_audio_window_s, position + cfg.tv_audio_window_s
    lines = [
        line["text"]
        for line in film.get("subtitles_near") or []
        if isinstance(line, dict)
        and isinstance(line.get("t_s"), int | float)
        and isinstance(line.get("text"), str)
        and low <= line["t_s"] <= high
    ]
    segments = getattr(transcript, "segments", None) or []
    low, high = position - cfg.tv_audio_window_s, position + cfg.tv_audio_window_s
    lines += [text for start, end, text in segments if low <= start <= high]
    return words_of(" ".join(lines))


def tv_audio_overlap(text: str, reference: list[str]) -> float:
    """The share of the question's words that appear in order in the TV's audio (a subsequence match)."""
    words = body_words(text)
    if not words or not reference:
        return 0.0
    matched = 0
    pos = 0
    for word in words:
        try:
            pos = reference.index(word, pos) + 1
        except ValueError:
            continue
        matched += 1
    return matched / len(words)


def heard_from_tv(
    text: str, state: dict[str, Any], cfg: IntentConfig, transcript: Any = None
) -> bool:
    """True when the text is the TV's own audio: a long text with no question or command cue, or mostly the words the TV
    gave near the position (a voice question picked up from the room)."""
    if len(body_words(text)) < cfg.min_words:
        return False
    if len(text) > cfg.tv_audio_max_chars and not has_cue(body_words(text), cfg):
        return True
    return tv_audio_overlap(text, tv_reference(state, cfg, transcript)) >= cfg.tv_audio_overlap


async def held_by_gate(
    svc: Any, user: str, body: dict[str, Any], text: str, device: str | None
) -> dict[str, Any] | None:
    """The gate for a voice question (`source` voice or listen, no `force`): the held answer, else None."""
    if body.get("source") not in GATED_SOURCES or body.get("force") is True:
        return None
    latest = svc.screens.latest(user, device)
    state = (latest or {}).get("state") or {}
    verdict = await svc.intent.judge(
        text,
        {"screen": state.get("screen"), "title": state.get("title")},
        body.get("source"),
        state=state,
    )
    if verdict.clear:
        return None
    held = {"held": True, "text": text, "reason": verdict.reason}
    if verdict.reason == R_TV_AUDIO:
        held["message"] = TV_AUDIO_HELD
    return held


class IntentGate:
    """Holds the rules, the one judgement call and the verdict counters (`intent_verdicts`)."""

    def __init__(self, cfg: Config, db, llm, clock=time.time, transcripts=None):
        self.cfg, self.db, self.llm, self.clock = cfg, db, llm, clock
        self.transcripts = transcripts

    @property
    def conf(self) -> IntentConfig:
        return self.cfg.intent

    def transcript_of(self, state: dict[str, Any]):
        video = state.get("video_id") if state.get("screen") == "player" else None
        return self.transcripts.cached(video) if self.transcripts and video else None

    async def judge(
        self,
        text: str,
        screen_context: dict[str, Any] | None = None,
        source: str | None = None,
        *,
        state: dict[str, Any] | None = None,
    ) -> Verdict:
        """The verdict for a voice text. Counted and logged by reason code; the text is never logged."""
        conf = self.conf
        if not conf.enabled:
            return Verdict(CLEAR, R_JUDGE_CLEAR)
        if state is not None and heard_from_tv(text, state, conf, self.transcript_of(state)):
            self.record(Verdict(ACCIDENTAL, R_TV_AUDIO), text, source)
            return Verdict(ACCIDENTAL, R_TV_AUDIO)
        verdict = rules(text, conf)
        if verdict is None:
            verdict = await self._model(text, screen_context or {})
        self.record(verdict, text, source)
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
        if data["clear"] or not self._holds(text):
            return Verdict(CLEAR, R_JUDGE_CLEAR)
        return Verdict(UNCLEAR, R_JUDGE_UNCLEAR)

    def _holds(self, text: str) -> bool:
        """The judge holds only a short text with no question or command cue; a longer one counts as clear."""
        words = body_words(text)
        return len(words) <= self.conf.judge_hold_max_words and not has_cue(words, self.conf)

    def record(self, verdict: Verdict, text: str = "", source: str | None = None) -> None:
        day = time.strftime("%Y-%m-%d", time.gmtime(self.clock()))
        if verdict.kind != CLEAR:
            words = body_words(text)
            log.info(
                "intent held kind=%s reason=%s words=%d source=%s start=%s",
                verdict.kind,
                verdict.reason,
                len(words),
                "listen" if source == "listen" else "voice",
                start_of(words, self.conf),
            )
        self.db.execute(
            "INSERT INTO intent_verdicts(day,kind,reason,n) VALUES(?,?,?,1)"
            " ON CONFLICT(day,kind,reason) DO UPDATE SET n=n+1",
            [day, verdict.kind, verdict.reason],
        )

    def held_count(self, days: int = 7, reason: str = R_TV_AUDIO) -> int:
        """How many voice questions were held for one reason in the last `days` days (`tv_audio_suspect` by default)."""
        since = time.strftime("%Y-%m-%d", time.gmtime(self.clock() - days * 86400))
        row = self.db.one(
            "SELECT COALESCE(SUM(n),0) AS n FROM intent_verdicts WHERE day>=? AND reason=?",
            [since, reason],
        )
        return int(row["n"])

    def counts(self, days: int = 7) -> list[dict[str, Any]]:
        since = time.strftime("%Y-%m-%d", time.gmtime(self.clock() - days * 86400))
        rows = self.db.all(
            "SELECT day,kind,reason,n FROM intent_verdicts WHERE day>=? ORDER BY day DESC, kind, reason",
            [since],
        )
        return [dict(row) for row in rows]
