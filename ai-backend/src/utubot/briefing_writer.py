"""The briefing writer (plan general-assistant-and-tv-briefing-plan r2, G3): a subject, its public pages read and one
model call that writes the briefing document. The document is checked with `briefing.problems` (one repair call names
what is wrong) and stored with `BriefingStore.save`. Only open-web pages are read, so a briefing is never `private`;
no media is filled here (slots stay empty until G4). Search and page reads are the research mode's, with its lists,
caches and pacing."""

from __future__ import annotations

import json
import logging
import re
import secrets
from typing import Any
from urllib.parse import urlsplit

from fastapi import Depends, FastAPI, HTTPException, Request

from .briefing import MARKUP_START, MODES, BriefingStore, problems
from .config import Config
from .llm import BACKGROUND, LLMClient, LLMError
from .researchmode.fetch import PageFetcher
from .researchmode.search import SearchService, rank

log = logging.getLogger(__name__)

SUBJECT_MAX_CHARS = 200
QUERY_MAX_CHARS = 200
SOURCE_TITLE_MAX_CHARS = 160
SOURCE_SITE_MAX_CHARS = 80
SOURCE_URL_MAX_CHARS = 2000
REPAIR_ATTEMPTS = 1
BRIEFING_ID_BYTES = 8
LANGUAGE_RE = re.compile(r"^[a-z]{2,3}(-[A-Za-z0-9]{2,8})*$")
URL_RE = re.compile(r"^https?://\S+$")
MARKUP_TAG = re.compile(r"</?[A-Za-z!][^<>]*>")

PLAN_SYSTEM = (
    "You plan web searches for a short illustrated briefing. Reply with one JSON object only: "
    '{"queries": ["..."]}. Give at most {count} distinct search queries that together cover the subject, '
    "its background, its present state and its most important facts. No commentary."
)

WRITE_SYSTEM = (
    "You write a briefing for a television magazine: a short sequence of pages about one subject, read with a remote. "
    "Use ONLY the numbered sources in the message; cite them as [n] in text. Never invent facts, names, dates or "
    "quotations; a quotation must appear word for word in a source. Reply with one JSON object, no markdown fence: "
    '{"title", "pages"}. "pages" has exactly {pages} items; each has "type" and "animation" and uses only these '
    "types with their fields:\n"
    '- cover: "title" (<=80), "subtitle" (<=160, optional)\n'
    '- text: "title" (<=120, optional), "body" (<=700)\n'
    '- quote: "quote" (<=300), "attribution" (<=120)\n'
    '- numbers: "title" (<=120), "items" [{"value" (<=20), "label" (<=120)}] (1 to 6)\n'
    '- timeline: "title" (<=120), "items" [{"when" (<=30), "text" (<=160)}] (2 to 8)\n'
    '- related: "title" (<=120), "items" [{"kind": "film", "title" (<=120), "note" (<=160, optional)}] (1 to 6)\n'
    '- sources: "title" (<=120)\n'
    'Animations: "ken-burns", "parallax", "count-up", "timeline-reveal", "fade" or "none". Each page may add '
    '"voice_text" (<=600 characters, the words spoken for the page, not the on-screen text). Text never contains HTML '
    "or markup. The first page is a cover and the last page is sources. Write in the language {language}."
)

REPAIR_SYSTEM = (
    "The briefing you wrote does not pass the check. Fix only the listed problems and reply with the whole corrected "
    "JSON object, nothing else."
)


def clean_text(value: Any, limit: int) -> str:
    text = value if isinstance(value, str) else ""
    return MARKUP_TAG.sub("", text).strip()[:limit].strip()


def clean_source(title: Any, url: Any, site: Any = None) -> dict[str, str] | None:
    clean_url = url.strip() if isinstance(url, str) else ""
    if not URL_RE.match(clean_url) or len(clean_url) > SOURCE_URL_MAX_CHARS:
        return None
    host = urlsplit(clean_url).hostname or ""
    clean_title = clean_text(title, SOURCE_TITLE_MAX_CHARS)
    if not clean_title:
        clean_title = clean_text(host, SOURCE_TITLE_MAX_CHARS)
    if not clean_title:
        clean_title = clean_text(clean_url, SOURCE_TITLE_MAX_CHARS)
    if not clean_title:
        return None
    clean_site = clean_text(site if site is not None else host, SOURCE_SITE_MAX_CHARS)
    return {"title": clean_title, "url": clean_url, "site": clean_site}


class BriefingFailed(RuntimeError):
    """The writer could not produce a valid briefing; the message is safe to show."""


class BriefingWriter:
    def __init__(
        self,
        cfg: Config,
        llm: LLMClient,
        store: BriefingStore,
        search: SearchService,
        fetcher: PageFetcher,
    ) -> None:
        self.cfg = cfg
        self.bc = cfg.briefing
        self.llm = llm
        self.store = store
        self.search = search
        self.fetcher = fetcher

    @property
    def ready(self) -> bool:
        return self.cfg.researchmode.enabled and self.search.configured

    async def write(self, user: str, subject: str, language: str, mode: str) -> dict[str, Any]:
        if not self.ready:
            raise BriefingFailed(
                "briefings need web research: [researchmode] enabled and a search url"
            )
        queries = await self._plan(subject, language)
        sources = await self._read(queries)
        if not sources:
            raise BriefingFailed("no pages could be read for this subject")
        messages = self._messages(subject, language, mode, sources)
        raw = await self._ask(messages)
        for attempt in range(REPAIR_ATTEMPTS + 1):
            shaped = self._shape(raw, subject, language, mode, sources)
            found = problems(shaped) if isinstance(raw, dict) else ["(document): not a JSON object"]
            if not found:
                return self.store.save(user, shaped)
            log.warning("briefing check failed attempt=%d problems=%d", attempt, len(found))
            if attempt == REPAIR_ATTEMPTS:
                break
            messages = messages + [
                {"role": "assistant", "content": json.dumps(raw, ensure_ascii=False)},
                {
                    "role": "user",
                    "content": REPAIR_SYSTEM + "\nProblems:\n" + "\n".join(f"- {p}" for p in found),
                },
            ]
            raw = await self._ask(messages)
        raise BriefingFailed("the writer's briefing did not pass the check")

    async def _plan(self, subject: str, language: str) -> list[str]:
        task = self.cfg.llm.summary
        messages = [
            {
                "role": "system",
                "content": PLAN_SYSTEM.replace("{count}", str(self.bc.search_queries)),
            },
            {"role": "user", "content": f"Subject: {subject}\nLanguage: {language}"},
        ]
        try:
            raw = await self.llm.chat_json(
                task, messages, priority=BACKGROUND, feature=task.feature
            )
        except (LLMError, ValueError):
            return [subject]
        listed = raw.get("queries") if isinstance(raw, dict) else None
        queries: list[str] = []
        for item in listed if isinstance(listed, list) else []:
            text = item.strip()[:QUERY_MAX_CHARS] if isinstance(item, str) else ""
            if text and text not in queries:
                queries.append(text)
        return queries[: self.bc.search_queries] or [subject]

    async def _read(self, queries: list[str]) -> list[dict[str, Any]]:
        outcomes = [await self.search.search(query) for query in queries]
        hits = rank(outcomes, self.cfg.researchmode)[: self.bc.max_pages]
        sources: list[dict[str, Any]] = []
        for hit in hits:
            page = await self.fetcher.fetch(hit.url)
            if not page.read or not page.text.strip():
                continue
            source = clean_source(page.title or hit.title or page.host, page.url)
            if source is None:
                continue
            sources.append(
                {
                    "number": len(sources) + 1,
                    **source,
                    "text": page.text[: self.bc.source_chars],
                }
            )
        return sources

    def _messages(
        self, subject: str, language: str, mode: str, sources: list[dict[str, Any]]
    ) -> list[dict[str, Any]]:
        listing = "\n\n".join(f"[{s['number']}] {s['title']}\n{s['text']}" for s in sources)
        system = WRITE_SYSTEM.replace("{pages}", str(MODES[mode])).replace("{language}", language)
        return [
            {"role": "system", "content": system},
            {
                "role": "user",
                "content": f"Subject: {subject}\nMode: {mode}\n\nSources:\n\n{listing}",
            },
        ]

    async def _ask(self, messages: list[dict[str, Any]]) -> Any:
        task = self.cfg.llm.briefing
        try:
            return await self.llm.chat_json(
                task,
                messages,
                priority=BACKGROUND,
                deadline_s=self.bc.write_deadline_s,
                feature=task.feature,
            )
        except (LLMError, ValueError):
            raise BriefingFailed("the writer did not answer") from None

    def _shape(
        self, raw: Any, subject: str, language: str, mode: str, sources: list[dict[str, Any]]
    ) -> dict[str, Any]:
        body = raw if isinstance(raw, dict) else {}
        return {
            "id": secrets.token_hex(BRIEFING_ID_BYTES),
            "title": body.get("title") or subject[:120],
            "subject": subject,
            "language": language,
            "mode": mode,
            "created_at": 0,
            "private": False,
            "assets": [],
            "sources": [
                source
                for s in sources
                if (source := clean_source(s.get("title"), s.get("url"), s.get("site"))) is not None
            ],
            "pages": body.get("pages") if isinstance(body.get("pages"), list) else [],
        }


class BadRequest(ValueError):
    """The request body is wrong; the message says how to fix it."""


def valid_language(value: Any) -> str:
    if not isinstance(value, str) or not LANGUAGE_RE.match(value):
        raise BadRequest("language must be a language code such as en")
    return value


def valid_subject(value: Any) -> str:
    if not isinstance(value, str) or not value.strip() or len(value.strip()) > SUBJECT_MAX_CHARS:
        raise BadRequest(f"subject must be 1 to {SUBJECT_MAX_CHARS} characters")
    if MARKUP_START.search(value):
        raise BadRequest("subject must not contain HTML or markup")
    return value.strip()


def install_briefing_writer_routes(app: FastAPI, d: Any) -> None:
    svc = d.svc
    current_user = d.current_user

    @app.post("/v1/me/briefings", status_code=201)
    async def briefing_post(request: Request, user=Depends(current_user)):
        try:
            body = await request.json()
        except ValueError:
            raise HTTPException(400, "body must be JSON") from None
        if not isinstance(body, dict):
            raise HTTPException(400, "body must be JSON")
        mode = body.get("mode")
        if mode is None:
            mode = svc.cfg.briefing.default_mode
        if not isinstance(mode, str) or mode not in MODES:
            raise HTTPException(400, "mode must be quick, accurate or deep")
        try:
            subject = valid_subject(body.get("subject"))
            language = body.get("language")
            if language is None:
                language = svc.cfg.research.answer_default_lang
            language = valid_language(language)
        except BadRequest as exc:
            raise HTTPException(400, str(exc)) from None
        try:
            doc = await svc.briefing_writer.write(user.name, subject, language, mode)
        except BriefingFailed as exc:
            raise HTTPException(502, str(exc)) from None
        return {"id": doc["id"], "mode": doc["mode"], "page_count": len(doc["pages"])}
