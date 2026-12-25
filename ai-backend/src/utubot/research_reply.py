"""Reading the writer's reply of phone research: a tolerant parse (fences, prose around the object, truncation,
trailing commas, single quotes), the last-resort text of a reply that is still JSON, and the sanitiser of the spoken line.
Pure functions; `research.py` decides what to do with the result."""

from __future__ import annotations

import json
import re
from dataclasses import dataclass
from typing import Any

from .llm import FENCE_RE, strip_thinking

JSON_KEYS = ("spoken", "blocks", "markdown", "type")
JSON_START_RE = re.compile(r'^\s*[\[{]|"(?:spoken|blocks)"\s*:')
JSON_OBJECT_START_RE = re.compile(r"^\s*[\[{]")
URL_RE = re.compile(r"https?://\S+|www\.\S+", re.IGNORECASE)
MARKER_RE = re.compile(r"\[\d{1,3}\]")
BRACE_RE = re.compile(r"[{}\[\]<>]")
JSON_TYPE_PAIR_RE = re.compile(r"""["']type["']\s*:\s*["'][A-Za-z_]+["']""", re.IGNORECASE)
JSON_KEY_RE = re.compile(r"""["'](?:%s)["']\s*:""" % "|".join(JSON_KEYS), re.IGNORECASE)  # noqa: UP031
STRING_FIELD_RE = r'"%s"\s*:\s*"((?:[^"\\]|\\.)*)"'
MAX_RAW_LOG_CHARS = 4000
REPAIR_FAILED = "the reply was not valid JSON"


@dataclass(frozen=True)
class Parsed:
    doc: Any
    truncated: bool
    problem: str | None


def _first_object(text: str) -> str | None:
    """The text of the first balanced `{...}` (quotes respected), or the unbalanced rest when the reply stops early."""
    start = text.find("{")
    if start < 0:
        return None
    depth = 0
    in_string = False
    escaped = False
    for index in range(start, len(text)):
        ch = text[index]
        if in_string:
            if escaped:
                escaped = False
            elif ch == "\\":
                escaped = True
            elif ch == '"':
                in_string = False
            continue
        if ch == '"':
            in_string = True
        elif ch == "{":
            depth += 1
        elif ch == "}":
            depth -= 1
            if depth == 0:
                return text[start : index + 1]
    return text[start:]


def _repair(text: str) -> Any:
    """`json-repair` (the `research` extra) on a fragment; it returns the object or raises ValueError."""
    try:
        import json_repair
    except ImportError:
        raise ValueError(REPAIR_FAILED) from None
    try:
        value = json_repair.repair_json(text, return_objects=True)
    except Exception:
        raise ValueError(REPAIR_FAILED) from None
    if not isinstance(value, dict) or not value:
        raise ValueError(REPAIR_FAILED)
    return value


def parse_reply(raw: str | None, *, truncated: bool = False) -> Parsed:
    """The writer's JSON object, read tolerantly: strict JSON first, then the first object of the reply (fences and
    prose dropped) repaired by `json-repair`. `truncated` is set when the object was cut before its end."""
    text = strip_thinking(raw or "").strip()
    if not text:
        return Parsed(None, truncated, REPAIR_FAILED)
    for candidate in [text, *(m.strip() for m in FENCE_RE.findall(text))]:
        try:
            value = json.loads(candidate)
        except json.JSONDecodeError:
            continue
        if isinstance(value, dict):
            return Parsed(value, truncated, None)
    fragment = _first_object(text)
    if fragment is None:
        return Parsed(None, truncated, REPAIR_FAILED)
    cut = fragment.count("{") != fragment.count("}") or fragment.rstrip().endswith(",")
    try:
        value = json.loads(fragment)
    except json.JSONDecodeError:
        try:
            value = _repair(fragment)
        except ValueError:
            return Parsed(None, truncated, REPAIR_FAILED)
        cut = True
    if not isinstance(value, dict):
        return Parsed(None, truncated, REPAIR_FAILED)
    return Parsed(value, truncated or cut, None)


def looks_like_json(text: str) -> bool:
    """True when a reply is (or starts as) the writer's JSON, so it must never be shown or spoken as prose."""
    return bool(JSON_START_RE.search(text or ""))


def is_json_text(text: str | None) -> bool:
    """True when one field of a reply is the writer's JSON object itself, so its words must never be shown or spoken:
    the field reads back as an object, or it opens as one and was cut before its end. A markdown link, a citation and
    prose that names a JSON key are not this."""
    value = (text or "").strip()
    if not value:
        return False
    try:
        if isinstance(json.loads(value), dict):
            return True
    except ValueError:
        pass
    return bool(JSON_OBJECT_START_RE.match(value)) and bool(JSON_KEY_RE.search(value))


def _loose_string(text: str, key: str) -> str | None:
    """The first `"key": "value"` string of a broken reply, unescaped as far as it goes."""
    match = re.search(STRING_FIELD_RE % re.escape(key), text, re.DOTALL)
    if not match:
        return None
    try:
        return json.loads('"' + match.group(1) + '"')
    except ValueError:
        return match.group(1).replace('\\"', '"').replace("\\n", " ")


def extract_text(raw: str | None) -> tuple[str | None, str | None]:
    """`(spoken, markdown)` pulled from a reply that is JSON but could not be parsed: the `spoken` string and the first
    `markdown` string of a text block. Either may be None."""
    text = raw or ""
    return _loose_string(text, "spoken"), _loose_string(text, "markdown")


def sanitise_spoken(text: str, limit: int) -> str:
    """Words only for speech: citations, links and JSON leftovers removed, sentences kept whole up to the limit."""
    cleaned = URL_RE.sub("", text)
    cleaned = MARKER_RE.sub("", cleaned)
    cleaned = re.sub(r"\[([^\]]+)\]\([^)]*\)", r"\1", cleaned)
    cleaned = BRACE_RE.sub(" ", cleaned)
    cleaned = JSON_TYPE_PAIR_RE.sub(" ", cleaned)
    cleaned = JSON_KEY_RE.sub(" ", cleaned)
    cleaned = re.sub(r'["`*_#]+', "", cleaned)
    cleaned = re.sub(r"\s+([.,;:!?])", r"\1", " ".join(cleaned.split())).strip(" ,;:")
    if len(cleaned) <= limit:
        return cleaned
    cut = cleaned[:limit]
    end = max(cut.rfind(mark) for mark in ".!?")
    return cut[: end + 1] if end > limit // 2 else cut.rstrip()


def clean_text(text: str, limit: int) -> str:
    """Display text from a reply that could not be parsed: JSON keys, citations and punctuation of the object removed."""
    cleaned = URL_RE.sub("", text)
    cleaned = MARKER_RE.sub("", cleaned)
    cleaned = re.sub(r"[{}\[\]]", " ", cleaned)
    cleaned = JSON_TYPE_PAIR_RE.sub(" ", cleaned)
    cleaned = JSON_KEY_RE.sub(" ", cleaned)
    cleaned = re.sub(r'"\s*,?\s*"?', " ", cleaned)
    cleaned = re.sub(r"\s+", " ", cleaned).strip(" ,:")
    return cleaned[:limit]


def raw_for_log(raw: str | None) -> str:
    return (raw or "")[:MAX_RAW_LOG_CHARS]
