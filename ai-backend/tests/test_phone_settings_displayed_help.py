"""The phone Settings search rows carry every displayed Microphone source help phrase (UTB-4201).

The Microphone source block shows each MicSource entry's help under its option. The search row must
carry those same phrases, whether it joins MicSource.entries' help or writes the full text literally;
when the schema carries phone.mic_source, its description and help must carry them too.
"""

from __future__ import annotations

import json
import re
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
MIC_SOURCE_KT = (
    ROOT
    / "phone"
    / "app"
    / "src"
    / "main"
    / "java"
    / "dev"
    / "utubot"
    / "phone"
    / "voice"
    / "MicSource.kt"
)
SETTINGS_SCREEN_KT = (
    ROOT
    / "phone"
    / "app"
    / "src"
    / "main"
    / "java"
    / "dev"
    / "utubot"
    / "phone"
    / "ui"
    / "SettingsScreen.kt"
)
SCHEMA_JSON = ROOT / "ai" / "settings" / "schema.json"

ENTRY_RE = re.compile(
    r'\(\s*"[^"]+",\s*MediaRecorder\.AudioSource\.[A-Z_]+,\s*"([^"]+)"',
    re.DOTALL,
)


def displayed_help_phrases() -> list[str]:
    phrases = ENTRY_RE.findall(MIC_SOURCE_KT.read_text(encoding="utf-8"))
    assert len(phrases) == 4, "MicSource.kt must carry the four option help phrases"
    return phrases


def settings_rows_block() -> str:
    screen = SETTINGS_SCREEN_KT.read_text(encoding="utf-8")
    assert "fun settingsRows" in screen, "SettingsScreen.kt has no settingsRows"
    return screen[screen.index("fun settingsRows") :]


def test_the_phone_search_rows_carry_every_displayed_mic_source_help_phrase():
    screen = SETTINGS_SCREEN_KT.read_text(encoding="utf-8")
    rows = settings_rows_block()
    joined = 'MicSource.entries.joinToString(" ") { "${it.label}: ${it.help}" }'
    if joined in rows:
        return
    if "MIC_SOURCE_HELP" in rows and joined in screen:
        return
    for phrase in displayed_help_phrases():
        assert phrase in rows, (
            f"the settings rows lost the displayed microphone help phrase {phrase!r}"
        )


def test_the_schema_mic_source_text_carries_every_displayed_help_phrase_when_present():
    schema = json.loads(SCHEMA_JSON.read_text(encoding="utf-8"))
    setting = next((s for s in schema["settings"] if s["key"] == "phone.mic_source"), None)
    if setting is None:
        return
    text = str(setting.get("description") or "") + " " + str(setting.get("help") or "")
    for phrase in displayed_help_phrases():
        assert phrase in text, (
            f"phone.mic_source schema text lost the displayed help phrase {phrase!r}"
        )
