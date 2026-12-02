"""Session controls said as a short phrase: they apply at once, without a model call and without confirmation."""

from __future__ import annotations

import re

QUIET, MORE, LESS = "quiet", "more", "less"
PHRASES = {
    QUIET: {
        "quiet",
        "be quiet",
        "quiet please",
        "shh",
        "shush",
        "hush",
        "silence",
        "not now",
        "sessiz",
    },
    MORE: {
        "more",
        "talk more",
        "say more",
        "speak more",
        "more please",
        "more remarks",
        "daha fazla",
    },
    LESS: {"less", "talk less", "say less", "speak less", "fewer", "less please", "daha az"},
}
STRIP_RE = re.compile(r"[^\w\s]", re.UNICODE)


def session_command(text: str) -> str | None:
    said = " ".join(STRIP_RE.sub(" ", text.lower()).split())
    for command, phrases in PHRASES.items():
        if said in phrases:
            return command
    return None
