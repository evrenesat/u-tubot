"""Briefings: the magazine-style presentation the TV shows (plan general-assistant-and-tv-briefing-plan r2, G1).

A briefing is one JSON document of pages with fixed types. Each page has text budgets, media slots that name an asset of the
briefing, an animation preset and an optional voice text. The schema is pydantic (the error paths come from it); `problems`
adds the checks across fields and names each problem by its path. Stored per user for `BriefingConfig.keep_days`.
"""

from __future__ import annotations

import hashlib
import json
import re
import secrets
import time
from pathlib import Path
from typing import Annotated, Any, Literal

from fastapi import Depends, FastAPI, HTTPException, Query, Request
from fastapi.responses import FileResponse, HTMLResponse, Response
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
MAX_ASSETS = 60
MAX_SOURCES = 40
MAX_PAGES = max(MODES.values())
VOICE_MAX_CHARS = 600
BODY_MAX_CHARS = 700
QUOTE_MAX_CHARS = 300
ATTRIBUTION_MAX_CHARS = 120
TITLE_MAX_CHARS = 120
SUBJECT_MAX_CHARS = 200
COVER_TITLE_MAX_CHARS = 80
SUBTITLE_MAX_CHARS = 160
CAPTION_MAX_CHARS = 200
SOURCE_TITLE_MAX_CHARS = 160
SOURCE_SITE_MAX_CHARS = 80
NUMBER_VALUE_MAX_CHARS = 20
NUMBER_LABEL_MAX_CHARS = 120
TIMELINE_WHEN_MAX_CHARS = 30
TIMELINE_TEXT_MAX_CHARS = 160
RELATED_TITLE_MAX_CHARS = 120
RELATED_NOTE_MAX_CHARS = 160
SLOT_QUERY_MAX_CHARS = 200
SLOT_CREDIT_MAX_CHARS = 200
SLOT_LICENSE_MAX_CHARS = 80
SLOT_ALT_MAX_CHARS = 200
URL_MAX_CHARS = 2000
LIST_MAX = 50
PAGE_TYPES = frozenset(
    {
        "cover",
        "text",
        "quote",
        "image",
        "gallery",
        "numbers",
        "timeline",
        "video",
        "related",
        "sources",
    }
)
VIEW_TOKEN_PREFIX = "utbv_"
VIEW_TOKEN_BYTES = 24
BRIEFING_UI = Path(__file__).parent / "web" / "ui" / "briefing"
ASSET_TYPES = {
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".webp": "image/webp",
}
ASSET_ID_RE = re.compile(r"^[A-Za-z0-9_-]{1,64}$")
ASSET_MEDIA_TYPE = "image/jpeg"
ASSET_CACHE_MAX_AGE_S = 3600

MARKUP_START = re.compile(r"</?[A-Za-z!][^<>]*")


def plain(value: str) -> str:
    if MARKUP_START.search(value):
        raise ValueError("must not contain HTML or markup")
    return value


def txt(limit: int, *, required: bool = True):
    return Annotated[
        str,
        StringConstraints(strip_whitespace=True, min_length=1 if required else 0, max_length=limit),
        AfterValidator(plain),
    ]


Url = Annotated[
    str,
    StringConstraints(strip_whitespace=True, pattern=r"^https?://\S+$", max_length=URL_MAX_CHARS),
    AfterValidator(plain),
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
    query: txt(SLOT_QUERY_MAX_CHARS)
    asset_id: AssetId | None = None
    origin: Origin
    credit: txt(SLOT_CREDIT_MAX_CHARS)
    license: txt(SLOT_LICENSE_MAX_CHARS, required=False) | None = None
    alt: txt(SLOT_ALT_MAX_CHARS)


class PageBase(Model):
    animation: Animation
    voice_text: txt(VOICE_MAX_CHARS, required=False) | None = None


class CoverPage(PageBase):
    type: Literal["cover"]
    title: txt(COVER_TITLE_MAX_CHARS)
    subtitle: txt(SUBTITLE_MAX_CHARS, required=False) | None = None
    slots: list[Slot] = Field(default_factory=list, max_length=1)


class TextPage(PageBase):
    type: Literal["text"]
    title: txt(TITLE_MAX_CHARS, required=False) | None = None
    body: txt(BODY_MAX_CHARS)


class QuotePage(PageBase):
    type: Literal["quote"]
    quote: txt(QUOTE_MAX_CHARS)
    attribution: txt(ATTRIBUTION_MAX_CHARS)


class ImagePage(PageBase):
    type: Literal["image"]
    caption: txt(CAPTION_MAX_CHARS)
    slots: list[Slot] = Field(min_length=1, max_length=1)


class GalleryPage(PageBase):
    type: Literal["gallery"]
    title: txt(TITLE_MAX_CHARS, required=False) | None = None
    slots: list[Slot] = Field(min_length=2, max_length=6)


class NumberItem(Model):
    value: txt(NUMBER_VALUE_MAX_CHARS)
    label: txt(NUMBER_LABEL_MAX_CHARS)


class NumbersPage(PageBase):
    type: Literal["numbers"]
    title: txt(TITLE_MAX_CHARS)
    items: list[NumberItem] = Field(min_length=1, max_length=6)


class TimelineItem(Model):
    when: txt(TIMELINE_WHEN_MAX_CHARS)
    text: txt(TIMELINE_TEXT_MAX_CHARS)


class TimelinePage(PageBase):
    type: Literal["timeline"]
    title: txt(TITLE_MAX_CHARS)
    items: list[TimelineItem] = Field(min_length=2, max_length=8)


class VideoPage(PageBase):
    type: Literal["video"]
    title: txt(TITLE_MAX_CHARS)
    caption: txt(CAPTION_MAX_CHARS, required=False) | None = None
    youtube_id: YouTubeId
    start_s: int = Field(0, ge=0, le=86400)
    slots: list[Slot] = Field(min_length=1, max_length=1)


class RelatedItem(Model):
    kind: Literal["video", "film"]
    title: txt(RELATED_TITLE_MAX_CHARS)
    youtube_id: YouTubeId | None = None
    note: txt(RELATED_NOTE_MAX_CHARS, required=False) | None = None


class RelatedPage(PageBase):
    type: Literal["related"]
    title: txt(TITLE_MAX_CHARS)
    items: list[RelatedItem] = Field(min_length=1, max_length=6)


class SourcesPage(PageBase):
    type: Literal["sources"]
    title: txt(TITLE_MAX_CHARS)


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
    title: txt(SOURCE_TITLE_MAX_CHARS)
    url: Url
    site: txt(SOURCE_SITE_MAX_CHARS, required=False) | None = None


class Briefing(Model):
    id: BriefingId
    title: txt(TITLE_MAX_CHARS)
    subject: txt(SUBJECT_MAX_CHARS)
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
    if len(loc) >= 3 and loc[0] == "pages" and loc[2] in PAGE_TYPES:
        loc = loc[:2] + loc[3:]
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
            if slot.origin == "generated" and not slot.credit.startswith("Generated"):
                found.append(
                    f"{where}.credit: a generated slot's credit must start with 'Generated'"
                )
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
        "page_count": len(doc["pages"]),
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


class BriefingViews:
    """Short-lived view tokens a paired TV asks for (`POST /v1/device/briefings/{id}/view`), bound to the user, the
    device and one briefing. Only the SHA-256 of the token is kept; a token expires `BriefingConfig.view_ttl_s` after
    it was made and is not single-use (the page fetches the document and its pictures with it)."""

    def __init__(self, cfg: BriefingConfig, clock=time.monotonic):
        self.cfg = cfg
        self.clock = clock
        self.records: dict[str, dict[str, Any]] = {}

    def _prune(self, now: float) -> None:
        for key in [k for k, rec in self.records.items() if rec["expires"] <= now]:
            del self.records[key]

    def create(self, user: str, device_id: str, briefing_id: str) -> tuple[str, float]:
        now = self.clock()
        self._prune(now)
        token = VIEW_TOKEN_PREFIX + secrets.token_urlsafe(VIEW_TOKEN_BYTES)
        self.records[hashlib.sha256(token.encode()).hexdigest()] = {
            "user": user,
            "device_id": device_id,
            "briefing_id": briefing_id,
            "created": now,
            "expires": now + self.cfg.view_ttl_s,
        }
        return token, self.cfg.view_ttl_s

    def resolve(self, token: str | None, briefing_id: str) -> str | None:
        """The user the token belongs to, when it is alive and bound to this briefing."""
        if not token:
            return None
        digest = hashlib.sha256(token.encode()).hexdigest()
        now = self.clock()
        self._prune(now)
        rec = self.records.get(digest)
        if rec is None or rec["briefing_id"] != briefing_id:
            return None
        return rec["user"]


def install_briefing_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    cfg = svc.cfg
    current_user = d.current_user

    async def briefing_user(request: Request, briefing_id: str, token: str | None = Query(None)):
        """The bearer/cookie caller of the briefing routes, or a valid view token bound to this briefing."""
        if token:
            name = svc.briefing_views.resolve(token, briefing_id)
            user = svc.auth.user_config(name) if name is not None else None
            if user is None:
                raise HTTPException(401, "invalid or expired view token")
            return user
        return await current_user(request)

    @app.get("/v1/me/briefings")
    async def briefings_list(user=Depends(current_user)):
        return {"briefings": svc.briefings.list(user.name)}

    @app.get("/v1/me/briefings/{briefing_id}")
    async def briefing_get(briefing_id: str, user=Depends(briefing_user)):
        doc = svc.briefings.get(user.name, briefing_id)
        if doc is None:
            raise HTTPException(404, "no such briefing")
        return doc

    @app.get("/v1/me/briefings/{briefing_id}/assets/{asset_id}")
    async def briefing_asset(briefing_id: str, asset_id: str, user=Depends(briefing_user)):
        """One stored picture of the briefing (`slot.asset_id`): a file in `[briefing] assets_dir` named by the id,
        else the cached JPEG bytes from the asset store."""
        if not ASSET_ID_RE.match(asset_id):
            raise HTTPException(400, "invalid asset id")
        doc = svc.briefings.get(user.name, briefing_id)
        if doc is None or asset_id not in doc.get("assets", []):
            raise HTTPException(404, "no such asset")
        directory = cfg.briefing.assets_dir.strip()
        if directory:
            root = Path(directory).resolve()
            for suffix, media in ASSET_TYPES.items():
                target = (root / f"{asset_id}{suffix}").resolve()
                if root in target.parents and target.is_file():
                    return FileResponse(
                        target, media_type=media, headers={"Cache-Control": "no-store"}
                    )
        data = svc.briefing_assets.data(asset_id)
        if data is not None:
            return Response(
                data,
                media_type=ASSET_MEDIA_TYPE,
                headers={"Cache-Control": f"private, max-age={ASSET_CACHE_MAX_AGE_S}"},
            )
        raise HTTPException(404, "no such asset")

    @app.post("/v1/device/briefings/{briefing_id}/view")
    async def briefing_view_token(briefing_id: str, request: Request, user=Depends(current_user)):
        """A paired TV asks for a short-lived view token for one of its user's briefings."""
        device_id = svc.auth.device_id_of(getattr(request.state, "principal", None))
        if device_id is None:
            raise HTTPException(403, "the briefing view is for a paired TV")
        doc = svc.briefings.get(user.name, briefing_id)
        if doc is None:
            raise HTTPException(404, "no such briefing")
        token, ttl = svc.briefing_views.create(user.name, device_id, briefing_id)
        return {
            "token": token,
            "expires_in_s": ttl,
            "url": f"/b/{briefing_id}?token={token}",
        }

    @app.get("/b/{briefing_id}")
    async def briefing_view_page(briefing_id: str, token: str | None = Query(None)):
        """The briefing viewer URL the TV's WebView opens with its view token; serves the static template page."""
        name = svc.briefing_views.resolve(token, briefing_id)
        if name is None:
            raise HTTPException(401, "invalid or expired view token")
        if svc.briefings.get(name, briefing_id) is None:
            raise HTTPException(404, "no such briefing")
        return HTMLResponse(
            (BRIEFING_UI / "index.html").read_text(),
            headers={"Cache-Control": "no-cache"},
        )
