"""Briefings: the magazine-style presentation the TV shows (plan general-assistant-and-tv-briefing-plan r2, G1).

A briefing is one JSON document of pages with fixed types. Each page has text budgets, media slots that name an asset of the
briefing, an animation preset and an optional voice text. The schema is pydantic (the error paths come from it); `problems`
adds the checks across fields and names each problem by its path. Stored per user for `BriefingConfig.keep_days`.
"""

from __future__ import annotations

import json
import re
import time
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException
from pydantic import (
    AfterValidator,
    BaseModel,
    ConfigDict,
    Field,
    StringConstraints,
    ValidationError,
)

from .config import BriefingConfig
from .db import Database
from .devicereports import SECONDS_PER_DAY

MODES = {"quick": 5, "accurate": 10, "deep": 20}
ANIMATIONS = ("ken-burns", "parallax", "count-up", "timeline-reveal", "fade", "none")
ORIGINS = ("web", "commons", "poster", "generated", "youtube")
MAX_ASSETS = 60
MAX_SOURCES = 40
MAX_PAGES = max(MODES.values())
VOICE_MAX_CHARS = 600
LIST_MAX = 50

MARKUP = re.compile(r"</?[A-Za-z!][^<>]*>")


def plain(value: str) -> str:
    if MARKUP.search(value):
        raise ValueError("must not contain HTML or markup")
    return value


def txt(limit: int, *, required: bool = True):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1 if required else 0, max_length=limit),
        AfterValidator(plain),
    ]


Url = Annotated[
    str, StringConstraints(strip_whitespace=True, pattern=r"^https?://\S+$", max_length=2000)
]
AssetId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{1,64}$")]
YouTubeId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{11}$")]
BriefingId = Annotated[str, StringConstraints(pattern=r"^[A-Za-z0-9_-]{6,64}$")]
Language = Annotated[str, StringConstraints(pattern=r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")]
Origin = Literal["web", "commons", "poster", "generated", "youtube"]
Animation = Literal["ken-burns", "parallax", "count-up", "timeline-reveal", "fade", "none"]


class Model(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Slot(Model):
    query: txt(200)
    asset_id: AssetId | None = None
    origin: Origin
    credit: txt(200)
    license: txt(80, required=False) | None = None
    alt: txt(200)


class PageBase(Model):
    animation: Animation
    voice_text: txt(VOICE_MAX_CHARS, required=False) | None = None


class CoverPage(PageBase):
    type: Literal["cover"]
    title: txt(80)
    subtitle: txt(160, required=False) | None = None
    slots: list[Slot] = Field(default_factory=list, max_length=1)


class TextPage(PageBase):
    type: Literal["text"]
    title: txt(120, required=False) | None = None
    body: txt(700)


class QuotePage(PageBase):
    type: Literal["quote"]
    quote: txt(300)
    attribution: txt(120)


class ImagePage(PageBase):
    type: Literal["image"]
    caption: txt(200)
    slots: list[Slot] = Field(min_length=1, max_length=1)


class GalleryPage(PageBase):
    type: Literal["gallery"]
    title: txt(120, required=False) | None = None
    slots: list[Slot] = Field(min_length=2, max_length=6)


class NumberItem(Model):
    value: txt(20)
    label: txt(120)


class NumbersPage(PageBase):
    type: Literal["numbers"]
    title: txt(120)
    items: list[NumberItem] = Field(min_length=1, max_length=6)


class TimelineItem(Model):
    when: txt(30)
    text: txt(160)


class TimelinePage(PageBase):
    type: Literal["timeline"]
    title: txt(120)
    items: list[TimelineItem] = Field(min_length=2, max_length=8)


class VideoPage(PageBase):
    type: Literal["video"]
    title: txt(120)
    caption: txt(200, required=False) | None = None
    youtube_id: YouTubeId
    start_s: int = Field(0, ge=0, le=86400)
    slots: list[Slot] = Field(min_length=1, max_length=1)


class RelatedItem(Model):
    kind: Literal["video", "film"]
    title: txt(120)
    youtube_id: YouTubeId | None = None
    note: txt(160, required=False) | None = None


class RelatedPage(PageBase):
    type: Literal["related"]
    title: txt(120)
    items: list[RelatedItem] = Field(min_length=1, max_length=6)


class SourcesPage(PageBase):
    type: Literal["sources"]
    title: txt(120)


Page = Annotated[
    CoverPage
    | TextPage
    | QuotePage
    | ImagePage
    | GalleryPage
    | NumbersPage
    | TimelinePage
    | VideoPage
    | RelatedPage
    | SourcesPage,
    Field(discriminator="type"),
]


class Source(Model):
    title: txt(160)
    url: Url
    site: txt(80, required=False) | None = None


class Briefing(Model):
    id: BriefingId
    title: txt(120)
    subject: txt(200)
    language: Language
    mode: Literal["quick", "accurate", "deep"]
    created_at: float = Field(ge=0)
    private: bool = False
    assets: list[AssetId] = Field(default_factory=list, max_length=MAX_ASSETS)
    sources: list[Source] = Field(default_factory=list, max_length=MAX_SOURCES)
    pages: list[Page] = Field(min_length=1, max_length=MAX_PAGES)


class BriefingInvalid(ValueError):
    def __init__(self, found: list[str]):
        super().__init__("; ".join(found))
        self.problems = found


def _path(loc: tuple[Any, ...]) -> str:
    return ".".join(str(part) for part in loc) if loc else "(document)"


def _links(doc: Briefing) -> list[str]:
    found: list[str] = []
    expected = MODES[doc.mode]
    if len(doc.pages) != expected:
        found.append(f"pages: a {doc.mode} briefing has {expected} pages, not {len(doc.pages)}")
    if len(set(doc.assets)) != len(doc.assets):
        found.append("assets: asset ids must be unique")
    known = set(doc.assets)
    for i, page in enumerate(doc.pages):
        slots = getattr(page, "slots", [])
        for j, slot in enumerate(slots):
            where = f"pages.{i}.slots.{j}"
            if slot.asset_id is not None and slot.asset_id not in known:
                found.append(f"{where}.asset_id: {slot.asset_id!r} is not in assets")
            if page.type == "video" and slot.origin != "youtube":
                found.append(f"{where}.origin: a video page's slot must be youtube")
        if page.type == "related":
            for j, item in enumerate(page.items):
                if item.kind == "video" and item.youtube_id is None:
                    found.append(f"pages.{i}.items.{j}.youtube_id: a video item needs youtube_id")
        if page.type == "sources" and not doc.sources:
            found.append(f"pages.{i}: a sources page needs sources")
    return found


def problems(raw: Any) -> list[str]:
    """Every problem of a briefing document as `path: message`; empty when it is valid."""
    try:
        doc = Briefing.model_validate(raw)
    except ValidationError as exc:
        return [f"{_path(err['loc'])}: {err['msg']}" for err in exc.errors()]
    return _links(doc)


def check(raw: Any) -> dict[str, Any]:
    """The validated document as plain JSON; raises `BriefingInvalid` with every problem."""
    found = problems(raw)
    if found:
        raise BriefingInvalid(found)
    return Briefing.model_validate(raw).model_dump(mode="json")


def summary(doc: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": doc["id"],
        "title": doc["title"],
        "subject": doc["subject"],
        "mode": doc["mode"],
        "language": doc["language"],
        "created_at": doc["created_at"],
        "private": doc["private"],
        "pages": len(doc["pages"]),
    }


class BriefingStore:
    def __init__(self, cfg: BriefingConfig, db: Database, clock=time.time):
        self.cfg, self.db, self.clock = cfg, db, clock

    def save(self, user: str, raw: Any) -> dict[str, Any]:
        now = self.clock()
        doc = check({**raw, "created_at": now}) if isinstance(raw, dict) else check(raw)
        self.db.execute(
            "INSERT OR REPLACE INTO briefings(user,id,json,created_at) VALUES(?,?,?,?)",
            [user, doc["id"], json.dumps(doc, separators=(",", ":")), now],
        )
        self.prune()
        return doc

    def get(self, user: str, briefing_id: str) -> dict[str, Any] | None:
        self.prune()
        row = self.db.one("SELECT json FROM briefings WHERE user=? AND id=?", [user, briefing_id])
        return None if row is None else json.loads(row["json"])

    def list(self, user: str, limit: int = LIST_MAX) -> list[dict[str, Any]]:
        self.prune()
        rows = self.db.all(
            "SELECT json FROM briefings WHERE user=? ORDER BY created_at DESC LIMIT ?",
            [user, limit],
        )
        return [summary(json.loads(row["json"])) for row in rows]

    def prune(self) -> None:
        self.db.execute(
            "DELETE FROM briefings WHERE created_at<?",
            [self.clock() - self.cfg.keep_days * SECONDS_PER_DAY],
        )


def install_briefing_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user

    @app.get("/v1/me/briefings")
    async def briefings_list(user=Depends(current_user)):
        return {"briefings": svc.briefings.list(user.name)}

    @app.get("/v1/me/briefings/{briefing_id}")
    async def briefing_get(briefing_id: str, user=Depends(current_user)):
        doc = svc.briefings.get(user.name, briefing_id)
        if doc is None:
            raise HTTPException(404, "no such briefing")
        return doc
