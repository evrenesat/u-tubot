"""The skill registry (ai/COMPANION_PLAN.md, section 6.4).

A skill is a typed task: one frozen dataclass declaring its input, what context it needs, the ordered
steps that make up its answer, how the result is reported, and how to build the model prompt from the
context. There is no plugin loader and no DSL: registering a skill is adding a dataclass to
:data:`REGISTRY`. Every skill reports in the same way, through the runner's ``report`` step.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from .. import models as m


@dataclass(frozen=True)
class ContextNeeds:
    screen: bool = False
    playback: bool = False
    search: bool = False
    visible: bool = False
    recent: bool = False
    # a skill that can answer without the screen at all (the answer says what it could not see)
    screen_optional: bool = True


@dataclass(frozen=True)
class Skill:
    id: str
    title: str
    input_kind: str  # none | optional | required
    context: ContextNeeds
    steps: tuple[str, ...]
    result_type: str = m.ResultType.TEXT
    report_screen: str = "card"
    report_controller: str = "text"
    report_inbox: bool = True
    cost: str = m.Cost.INSTANT
    model_task: str = "companion.answer"
    prompt_key: str | None = None
    deadline_s: float = 60.0

    def context_parts(self) -> list[str]:
        parts: list[str] = []
        if self.context.screen:
            parts.append("screen")
        if self.context.recent:
            parts.append("recent")
        if self.context.search:
            parts.append("search")
        if self.context.playback:
            parts.append("playback")
        if self.context.visible:
            parts.append("visible")
        return parts or ["screen"]

    def requires_screen(self) -> bool:
        return bool(self.context.screen and not self.context.screen_optional)


class SkillRegistry:
    def __init__(self, skills: list[Skill]):
        self._by_id = {s.id: s for s in skills}

    def get(self, skill_id: str) -> Skill | None:
        return self._by_id.get(skill_id)

    def ids(self) -> list[str]:
        return list(self._by_id)

    def public(self) -> list[dict[str, Any]]:
        return [
            {
                "id": s.id,
                "title": s.title,
                "input": s.input_kind,
                "result": s.result_type,
                "cost": s.cost,
                "context": {
                    "screen": s.context.screen,
                    "playback": s.context.playback,
                    "search": s.context.search,
                    "visible": s.context.visible,
                    "recent": s.context.recent,
                },
            }
            for s in self._by_id.values()
        ]


def _what_am_i_seeing() -> Skill:
    return Skill(
        id="what_am_i_seeing",
        title="What am I seeing?",
        input_kind="optional",
        context=ContextNeeds(screen=True, playback=True, recent=True, screen_optional=True),
        steps=("need_context", "gather", "answer", "report"),
        result_type=m.ResultType.TEXT,
        report_screen="banner",
        report_controller="text",
        report_inbox=True,
        cost=m.Cost.INSTANT,
        model_task="companion.answer",
        prompt_key="companion/what-am-i-seeing",
    )


REGISTRY = SkillRegistry(
    [
        _what_am_i_seeing(),
    ]
)
