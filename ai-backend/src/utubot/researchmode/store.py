"""The research mode caches (plan 2.6): one row per search answer, per canonical page URL and per
host's `robots.txt`, stored once and reused by every later request. An expired row is replaced on the
next use; a nightly sweep is not needed at this size. Read pages live `page_ttl_d` days, refused and
failed ones `page_fail_ttl_h` hours, so a wall that clears is picked up quickly."""

from __future__ import annotations

import hashlib
import json
from typing import Any

from ..db import Database
from .urls import fold_query


class ResearchStore:
    def __init__(self, db: Database) -> None:
        self.db = db

    @staticmethod
    def search_key(query: str, language: str, version: str) -> str:
        """sha256(folded query, language, settings version) of plan 2.6."""
        folded = fold_query(query).lower()
        return hashlib.sha256(f"{folded}\n{language}\n{version}".encode()).hexdigest()

    def get_search(self, key: str, ttl_s: float, now: float) -> tuple[list[dict], int] | None:
        """The stored answer as `(result rows, results the lists dropped)`; `None` when there is no
        fresh row. The count is stored with the hits so a cached run reports it like a fresh one."""
        row = self.db.one(
            "SELECT results, created_at FROM research_searches WHERE cache_key=?", [key]
        )
        if row is None or now - row["created_at"] > ttl_s:
            return None
        try:
            doc = json.loads(row["results"])
        except ValueError:
            return None
        if not isinstance(doc, dict) or not isinstance(doc.get("hits"), list):
            return None
        return doc["hits"], int(doc.get("filtered") or 0)

    def put_search(
        self,
        key: str,
        language: str,
        results: list[dict[str, Any]],
        filtered: int,
        now: float,
    ) -> None:
        doc = {"filtered": filtered, "hits": results}
        self.db.execute(
            "INSERT OR REPLACE INTO research_searches(cache_key, language, results, created_at)"
            " VALUES(?,?,?,?)",
            [key, language, json.dumps(doc, ensure_ascii=False), now],
        )

    @staticmethod
    def page_key(canonical: str) -> str:
        return hashlib.sha256(canonical.encode()).hexdigest()

    def get_page(
        self, key: str, now: float, *, read_ttl_s: float, fail_ttl_s: float
    ) -> dict[str, Any] | None:
        row = self.db.one("SELECT * FROM research_pages WHERE cache_key=?", [key])
        if row is None:
            return None
        ttl_s = read_ttl_s if row["state"] == "read" else fail_ttl_s
        if now - row["created_at"] > ttl_s:
            return None
        return dict(row)

    def put_page(self, key: str, page: dict[str, Any], now: float) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO research_pages(cache_key, url, final_url, status, state, reason,"
            " via, title, date, image, text, text_sha256, bytes, created_at)"
            " VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?,?)",
            [
                key,
                page.get("url", ""),
                page.get("final_url"),
                page.get("status"),
                page.get("state", "failed"),
                page.get("reason", ""),
                page.get("via", "plain"),
                page.get("title"),
                page.get("date"),
                page.get("image"),
                page.get("text"),
                page.get("text_sha256"),
                page.get("bytes", 0),
                now,
            ],
        )

    def get_robots(self, host: str, ttl_s: float, now: float) -> str | None:
        """The stored `robots.txt` body (`""` when it could not be read, which leaves the host allowed);
        `None` when there is no fresh row."""
        row = self.db.one("SELECT body, created_at FROM research_robots WHERE host=?", [host])
        if row is None or now - row["created_at"] > ttl_s:
            return None
        return row["body"] if row["body"] is not None else ""

    def put_robots(self, host: str, body: str, now: float) -> None:
        self.db.execute(
            "INSERT OR REPLACE INTO research_robots(host, body, created_at) VALUES(?,?,?)",
            [host, body, now],
        )
