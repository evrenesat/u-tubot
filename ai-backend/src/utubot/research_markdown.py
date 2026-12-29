"""Research entries as Markdown: one entry or a whole session (`GET /v1/me/research/{id}.md`,
`GET /v1/me/research/sessions/{id}.md`). Pure rendering of stored rows; the routes fetch them. Pictures and video
links are plain links to their addresses, the sources are numbered as the `[n]` citations of the answer. The export
carries no tokens, no frame bytes and no screen state beyond the About line. See `ai/CONTRACT.md` ("Phone research")."""

from __future__ import annotations

import json
import re
from datetime import UTC, datetime
from typing import Any

from .research import DOCUMENT_KEY, HERO_FRAME, MD_IMAGE_RE
from .screens import about_of

DEFAULT_TITLE = "Research"
YOUTUBE_WATCH = "https://www.youtube.com/watch?v={id}"
FRAME_PATH = "/v1/me/research/{id}/frame"
HEADING_LINE = re.compile(r"^(#{1,6})(\s)", re.M)


def about_line(about: dict[str, Any] | None) -> str:
    """The About line as the pages show it; "" when nothing is known."""
    text = str((about or {}).get("text") or "").strip()
    if not text:
        return ""
    kind = (about or {}).get("kind")
    if kind == "stale":
        return f"About: {text} (the TV had not reported for a while)"
    if kind == "latest":
        return f"About: {text} (latest the TV reported)"
    return f"About: {text}"


def task_entry(row: Any) -> dict[str, Any]:
    """A research task row as the renderer reads it (the answer and the About line parsed, the frame left out)."""
    screen = json.loads(row["screen"]) if row["screen"] else {}
    return {
        "id": int(row["id"]),
        "parent_id": row["parent_id"],
        "question": row["question"] or "",
        "mode": row["mode"],
        "status": row["status"],
        "error": row["error"],
        "created_at": float(row["created_at"]),
        "answer": json.loads(row["answer"]) if row["answer"] else None,
        "about": about_of(screen),
    }


def entry_markdown(task: dict[str, Any]) -> str:
    return _join(_entry_blocks(task, 1))


def session_markdown(session: dict[str, Any], tasks: list[dict[str, Any]]) -> str:
    """The session as a document: its title, the video it is about, then every entry, follow-ups under their parent."""
    out = [f"# {_text(session['title'])}"]
    if session.get("subject_kind") == "video" and session.get("subject_id"):
        out.append(f"**Video:** {_youtube(session['subject_id'], 0)}")
    out.append(f"**Entries:** {len(tasks)}")
    out.append(f"**Updated:** {_stamp(session['updated_at'])}")
    ids = {task["id"] for task in tasks}
    children: dict[int, list[dict[str, Any]]] = {}
    roots: list[dict[str, Any]] = []
    for task in tasks:
        if task["parent_id"] in ids:
            children.setdefault(task["parent_id"], []).append(task)
        else:
            roots.append(task)

    def walk(task: dict[str, Any], depth: int) -> None:
        out.extend(_entry_blocks(task, min(2 + depth, 6)))
        for kid in children.get(task["id"], []):
            walk(kid, depth + 1)

    for task in roots:
        walk(task, 0)
    return _join(out)


def _join(blocks: list[str]) -> str:
    return "\n\n".join(block for block in blocks if block).rstrip() + "\n"


def _hashes(level: int) -> str:
    return "#" * max(1, min(level, 6))


def _text(value: Any) -> str:
    return " ".join(str(value or "").split())


def _label(value: Any) -> str:
    return _text(value).replace("\\", "\\\\").replace("[", "\\[").replace("]", "\\]")


def _href(url: Any) -> str:
    return str(url or "").replace(" ", "%20").replace("(", "%28").replace(")", "%29")


def _stamp(seconds: Any) -> str:
    return datetime.fromtimestamp(float(seconds), UTC).strftime("%Y-%m-%d %H:%M UTC")


def _youtube(video_id: str, start: Any) -> str:
    link = YOUTUBE_WATCH.format(id=video_id)
    try:
        offset = int(start or 0)
    except (TypeError, ValueError):
        offset = 0
    return f"{link}&t={offset}s" if offset > 0 else link


def _picture(caption: Any, url: Any) -> str:
    label = _label(caption)
    return f"[Picture: {label}]({_href(url)})" if label else f"[Picture]({_href(url)})"


def _source(url: Any) -> str:
    return f" ([source]({_href(url)}))" if url else ""


def _shift(markdown: str, by: int) -> str:
    if by <= 0:
        return markdown
    return HEADING_LINE.sub(lambda m: "#" * min(6, len(m.group(1)) + by) + m.group(2), markdown)


def _pictures(blocks: list[dict[str, Any]]) -> list[tuple[str, str]]:
    out: list[tuple[str, str]] = []
    for block in blocks:
        if block.get("type") == "image" and block.get("url"):
            out.append((block.get("caption") or "", block["url"]))
        elif block.get("type") == "card" and block.get("image"):
            out.append((block.get("title") or "", block["image"]))
    return out


def _entry_blocks(task: dict[str, Any], level: int) -> list[str]:
    answer = task.get("answer") or {}
    document = answer.get(DOCUMENT_KEY) or {}
    blocks = answer.get("blocks") or []
    question = _text(task["question"])
    title = _text(document.get("title")) or question or DEFAULT_TITLE
    out = [f"{_hashes(level)} {_text(title)}"]
    if question:
        out.append(f"**Question:** {question}")
    out.append(f"**Mode:** {task['mode']}")
    out.append(f"**Time:** {_stamp(task['created_at'])}")
    line = about_line(task.get("about"))
    if line:
        out.append(line)
    if task["status"] == "failed":
        out.append(
            f"**Failed:** {_text(task.get('error')) or 'The research could not be completed.'}"
        )
    elif task["status"] != "done":
        out.append(f"**Status:** {task['status']}")
    elif document:
        out.extend(_document(document, task["id"], blocks, level))
    else:
        out.extend(_blocks(blocks, level))
    out.extend(_sources(blocks, level))
    return out


def _document(
    document: dict[str, Any], task_id: int, blocks: list[dict[str, Any]], level: int
) -> list[str]:
    out: list[str] = []
    if document.get("subtitle"):
        out.append(f"*{_text(document['subtitle'])}*")
    shown: set[str] = set()
    hero = document.get("hero_image")
    if hero:
        url = FRAME_PATH.format(id=task_id) if hero == HERO_FRAME else hero
        out.append(_picture("", url))
        shown.add(url)
    markdown = document.get("markdown") or ""
    body = MD_IMAGE_RE.sub(lambda m: _picture(m.group(1), m.group(2)), markdown)
    out.append(_shift(body.strip(), level - 1))
    extra = [
        (caption, url)
        for caption, url in _pictures(blocks)
        if url not in shown and url not in markdown
    ]
    if extra:
        out.append(f"{_hashes(level + 1)} Pictures")
        out.extend(_picture(caption, url) for caption, url in extra)
    return out


def _blocks(blocks: list[dict[str, Any]], level: int) -> list[str]:
    out: list[str] = []
    for block in blocks:
        kind = block.get("type")
        if kind == "text":
            out.append(str(block.get("markdown") or "").strip())
        elif kind == "heading":
            out.append(f"{_hashes(level + 1)} {_text(block.get('text'))}")
        elif kind == "image" and block.get("url"):
            out.append(
                _picture(block.get("caption"), block["url"]) + _source(block.get("source_url"))
            )
        elif kind == "card":
            lines = [f"{_hashes(level + 1)} {_text(block.get('title'))}"]
            if block.get("subtitle"):
                lines.append(f"*{_text(block['subtitle'])}*")
            lines += [f"- **{_text(k)}:** {_text(v)}" for k, v in block.get("facts") or []]
            if block.get("image"):
                lines.append(_picture(block.get("title"), block["image"]))
            if block.get("url"):
                lines.append(f"[Open]({_href(block['url'])})")
            out.append("\n".join(lines))
        elif kind == "video" and block.get("youtube_id"):
            title = _label(block.get("title")) or "Video on YouTube"
            out.append(f"[{title}]({_youtube(block['youtube_id'], block.get('start_s'))})")
        elif kind == "timeline":
            out.append(
                "\n".join(
                    f"- **{_text(i.get('t'))}** {_text(i.get('label'))}"
                    for i in block.get("items") or []
                )
            )
        elif kind == "quote":
            quoted = "\n".join("> " + line for line in str(block.get("text") or "").splitlines())
            if block.get("source_url"):
                quoted += f"\n>\n> \u2014 [source]({_href(block['source_url'])})"
            out.append(quoted)
        elif kind == "table":
            out.append(_table(block.get("columns") or [], block.get("rows") or []))
        elif kind == "spoiler" and block.get("markdown"):
            warning = _text(block.get("warning"))
            head = f"**Spoiler:** {warning}" if warning else "**Spoiler:**"
            quoted = "\n".join(
                "> " + line for line in str(block["markdown"]).splitlines()
            )
            out.append(f"{head}\n\n{quoted}")
    return [block for block in out if block]


def _table(columns: list[Any], rows: list[list[Any]]) -> str:
    def line(cells: list[Any]) -> str:
        return "| " + " | ".join(_text(c).replace("|", "\\|") for c in cells) + " |"

    body = [line(list(row) + [""] * (len(columns) - len(row))) for row in rows]
    return "\n".join([line(columns), "| " + " | ".join("---" for _ in columns) + " |", *body])


def _sources(blocks: list[dict[str, Any]], level: int) -> list[str]:
    links = next((b for b in blocks if b.get("type") == "links"), None)
    items = (links or {}).get("items") or []
    if not items:
        return []
    lines = [f"{_hashes(level + 1)} Sources"]
    for number, item in enumerate(items, 1):
        site = f" ({_text(item['site'])})" if item.get("site") else ""
        lines.append(
            f"{number}. [{_label(item.get('title') or item['url'])}]({_href(item['url'])}){site}"
        )
    return ["\n".join(lines)]
