"""Search over the settings schema (`GET /v1/settings/index`): every setting by title, path and help text.

The index is built from `ai/settings/schema.json` (the same registry the web Settings page, the TV and the phone
app settings read), so the web Settings page finds a new setting with no UI edit; the phone maps the hits onto its
own settings rows and needs a row for a new phone setting. A setting's help text is its `description` plus its
optional schema `help` field. A match ranks title over path over help text. Matching ignores case and accents; a
query matches when every word is found in one of the fields. Every matching setting is returned, with no cap.
"""

from __future__ import annotations

import unicodedata
from typing import Any

RANK = {"title": 0, "path": 1, "help": 2}
NAMES = {v: k for k, v in RANK.items()}
SNIPPET_CHARS = 80


def fold(text: str) -> str:
    """Lower case with accents removed, so `café` and `CAFE` compare equal."""
    decomposed = unicodedata.normalize("NFKD", str(text or ""))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def words_of(query: str) -> list[str]:
    return fold(query).split()


def _snippet(text: str, needle: str) -> str:
    """A window of `text` around the first hit of `needle`, with the original letters."""
    folded = fold(text)
    at = folded.find(needle)
    if at == -1 or len(text) <= SNIPPET_CHARS:
        return text[:SNIPPET_CHARS]
    start = max(0, at - SNIPPET_CHARS // 4)
    return ("..." if start else "") + text[start : start + SNIPPET_CHARS]


def _field_rank(fields: dict[str, str], word: str) -> int | None:
    """The best rank of the first field that holds `word`, or None when no field does."""
    for name in ("title", "path", "help"):
        if word in fold(fields[name]):
            return RANK[name]
    return None


def _help_text(setting: dict[str, Any]) -> str:
    """The description plus the schema `help` field, when the setting carries one."""
    parts = [str(setting.get("description") or ""), str(setting.get("help") or "")]
    return " ".join(part for part in parts if part).strip()


def _entry(setting: dict[str, Any], group_titles: dict[str, str]) -> dict[str, Any]:
    group = setting["group"]
    return {
        "key": setting["key"],
        "title": setting["title"],
        "path": group_titles.get(group, group),
        "help": _help_text(setting),
        "group": group,
        "type": setting["type"],
    }


def build(schema: dict[str, Any]) -> list[dict[str, Any]]:
    """Every setting of the schema as an index entry, in the schema's own order."""
    group_titles = {g["id"]: g["title"] for g in schema.get("groups", [])}
    return [_entry(s, group_titles) for s in schema.get("settings", [])]


def search(
    index: list[dict[str, Any]], query: str, limit: int | None = None
) -> list[dict[str, Any]]:
    """The entries matching every word of `query`, best rank first (then schema order); all matches unless `limit` is given."""
    words = words_of(query)
    if not words:
        return []
    scored: list[tuple[int, int, dict[str, Any]]] = []
    for position, entry in enumerate(index):
        fields = {
            "title": entry["title"],
            "path": entry["path"],
            "help": entry["help"],
        }
        ranks = [_field_rank(fields, word) for word in words]
        if any(r is None for r in ranks):
            continue
        best = min(ranks)
        field = NAMES[best]
        word = words[ranks.index(best)]
        out = dict(entry)
        out["rank"] = field
        out["snippet"] = _snippet(fields[field], fold(word))
        scored.append((best, position, out))
    scored.sort(key=lambda item: (item[0], item[1]))
    matched = [item[2] for item in scored]
    return matched[:limit] if limit is not None else matched
