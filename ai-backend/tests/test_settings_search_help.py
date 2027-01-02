"""The settings search (UTB-1659): one index of title, description and help text serves the phone,
the web and the TV. Each client keeps its own copy of the rule, so this test reads the three sources and
applies the rule they share: every word of the query matches inside the title, the description or help text
(web), the title, section path or help text (phone), or the title, dialog title, path or help text (TV), case and
accents ignored. The cache settings are checked against the TV index (ai/PHONE_SETTINGS_SEARCH_PLAN.md).
"""

from __future__ import annotations

import json
import re
import unicodedata
from pathlib import Path

from utubot import settingsindex as si
from utubot import settingsschema as ss

ROOT = Path(__file__).resolve().parents[2]
WEB_SETTINGS_JS = (
    ROOT / "ai-backend" / "src" / "utubot" / "web" / "ui" / "js" / "pages" / "settings.js"
)
PHONE_MATCHER_KT = (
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
    / "SettingsSearch.kt"
)
PHONE_SCREEN_KT = (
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
TV_INDEX_JSON = ROOT / "common" / "src" / "main" / "assets" / "settings_index.json"
TV_SEARCH_JAVA = (
    ROOT
    / "common"
    / "src"
    / "main"
    / "java"
    / "com"
    / "liskovsoft"
    / "smartyoutubetv2"
    / "common"
    / "app"
    / "presenters"
    / "settings"
    / "SettingsSearch.java"
)


def fold(text: str) -> str:
    """The rule all three clients share: lower case without accents ("Émission" and "emission" are the same)."""
    decomposed = unicodedata.normalize("NFD", str(text or ""))
    return "".join(c for c in decomposed if not unicodedata.combining(c)).lower()


def words(query: str) -> list[str]:
    return fold(query).split()


def matches_every_word(query: str, fields: dict[str, str]) -> bool:
    ws = words(query)
    if not ws:
        return True
    folded = {fold(v) for v in fields.values()}
    return all(any(word in field for field in folded) for word in ws)


# ---- the web admin (settings.js) ----------------------------------------------------------------


def web_searchable_fields() -> list[str]:
    source = WEB_SETTINGS_JS.read_text(encoding="utf-8")
    found = re.search(r"const SEARCHABLE = \[(.*?)\];", source)
    assert found, "settings.js has no SEARCHABLE list"
    return re.findall(r'"([^"]+)"', found.group(1))


def web_matches(setting: dict, query: str) -> bool:
    """The matches() rule of settings.js over the fields its SEARCHABLE names."""
    return matches_every_word(
        query, {field: setting.get(field, "") for field in web_searchable_fields()}
    )


def test_the_web_search_reads_the_three_fields_of_the_shared_index():
    assert web_searchable_fields() == ["title", "description", "help"]


def test_the_web_finds_a_setting_by_its_help_text_alone():
    schema = ss.default_schema()
    with_help = [s for s in schema.doc["settings"] if s.get("help")]
    assert with_help, "the schema has no setting with help text"
    for setting in with_help:
        others = fold(" ".join(str(setting.get(f, "")) for f in ("title", "description", "key")))
        help_words = setting["help"].split()
        phrases = [" ".join(help_words[i : i + 2]) for i in range(len(help_words) - 1)]
        phrase = next((p for p in phrases if p not in others), None)
        assert phrase, f"{setting['key']}: no help phrase the other fields do not hold"
        assert web_matches(setting, phrase)


def test_the_web_search_is_case_insensitive_and_matches_partial_words():
    schema = ss.default_schema()
    setting = schema.by_key["ai.assess"]
    assert web_matches(setting, "CLICKBAIT")
    assert web_matches(setting, "clickbait and unwanted videos in the rows")
    assert web_matches(setting, "unwant")  # a word inside a longer one
    assert not web_matches(setting, "clickbait captions")  # every word must match


# ---- the phone app (SettingsScreen.kt + SettingsSearch.kt) --------------------------------------


def test_the_phone_screen_has_a_search_field_over_the_shared_rule():
    screen = PHONE_SCREEN_KT.read_text(encoding="utf-8")
    matcher = PHONE_MATCHER_KT.read_text(encoding="utf-8")
    assert 'label = { Text("Search settings") }' in screen
    assert "settingsRows(phrase, settings.listenScope)" in screen
    assert "SettingsSearch.results(" in screen
    assert "UtubotApi(address, token).settingsIndex(query)" in screen
    # the phone half of the rule: title, path and help, case and accents ignored (the key only maps server hits)
    assert (
        "Normalizer.Form.NFD" in matcher
        and "lowercase()" in matcher
        and "it.contains(word)" in matcher
        and "title" in matcher
        and "path" in matcher
        and "help" in matcher
    )
    rank_source = matcher[matcher.index("fun rank") : matcher.index("fun fromServer")]
    assert "row.key" not in rank_source


def test_the_phone_rows_carry_the_help_text_of_the_screen():
    screen = PHONE_SCREEN_KT.read_text(encoding="utf-8")
    rows = screen[screen.index("fun settingsRows") :]
    # a phrase only the help text holds must be in a row's help, as on the screen
    for phrase in (
        "dictation",
        "resumes by itself",
        "nothing is read aloud",
    ):
        assert phrase in rows, f"the settings rows lost the help phrase {phrase!r}"
    # the wake word search row carries the schema description and both scope help lines, so an online
    # and an offline search return the same rows whatever ListenScope is (the screen still shows one line)
    assert "WAKE_WORD_SEARCH_HELP" in rows, "the wake word row does not carry both scope help lines"
    assert "WAKE_LISTENS_WHEN_RUNNING" in screen and "WAKE_LISTENS_ON_SCREEN" in screen
    assert "The wake word listens while the app is running." in screen
    assert "The wake word listens while the app is on screen." in screen
    assert "wakeWordHelp(settings.listenScope)" in screen, (
        "the screen no longer shows the active scope line"
    )


def test_the_microphone_source_option_help_phrases_are_in_the_row_and_the_schema():
    screen = PHONE_SCREEN_KT.read_text(encoding="utf-8")
    rows = screen[screen.index("fun settingsRows") :]
    mic_source = (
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
    ).read_text(encoding="utf-8")
    schema = ss.default_schema()
    setting = schema.by_key["phone.mic_source"]
    server = fold(setting["description"] + " " + setting.get("help", ""))
    phrases = (
        "The default and the best choice.",
        "Many phones add automatic gain here, so the level changes.",
        "Raw sound with no gain or noise handling: quiet and noisy. Not on every phone.",
        "Test builds only: plays a file instead of the microphone.",
    )
    for phrase in phrases:
        assert fold(phrase) in server, f"the schema misses the microphone source help {phrase!r}"
        assert phrase in mic_source, f"the microphone source option misses the help {phrase!r}"
    assert "MIC_SOURCE_HELP" in rows, (
        "the phone microphone source row does not carry the option help"
    )
    assert 'MicSource.entries.joinToString(" ") { "${it.label}: ${it.help}" }' in screen
    for query in (
        "best choice",
        "many phones",
        "level changes",
        "not on every phone",
        "plays a file",
    ):
        hits = si.search(si.build(schema.doc), query, limit=len(schema.doc["settings"]))
        assert any(hit["key"] == "phone.mic_source" for hit in hits), query


def test_the_phone_row_keys_are_the_server_index_keys():
    screen = PHONE_SCREEN_KT.read_text(encoding="utf-8")
    phone_keys = set(re.findall(r'"(phone\.[a-z0-9_]+)"', screen))
    assert len(phone_keys) == 18, sorted(phone_keys)
    schema = ss.default_schema()
    index_keys = {e["key"] for e in si.build(schema.doc)}
    assert phone_keys <= index_keys
    assert {s["key"] for s in schema.doc["settings"] if s.get("clients") == ["phone"]} == phone_keys


# ---- the TV (settings_index.json + SettingsSearch.java) ------------------------------------------


def tv_index() -> list[dict]:
    return json.loads(TV_INDEX_JSON.read_text(encoding="utf-8"))["entries"]


def tv_matches(entry: dict, query: str) -> bool:
    """The SettingsSearch.rank rule: every word of the query inside the title, dialog title, path or help."""
    return matches_every_word(
        query,
        {
            "title": entry["title"],
            "dialog": entry.get("dialog", ""),
            "path": entry.get("path", ""),
            "help": entry.get("help", ""),
        },
    )


def test_the_tv_search_rule_ignores_case_and_accents():
    java = TV_SEARCH_JAVA.read_text(encoding="utf-8")
    assert (
        "HELP_CONTAINS" in java and "Normalizer.Form.NFD" in java
    )  # the help text is one of the fields
    entry = {"title": "Émission", "dialog": "", "path": "", "help": "un problème"}
    assert tv_matches(entry, "EMISSION")
    assert tv_matches(entry, "probleme")


def test_the_cache_settings_are_in_the_tv_index_and_the_tv_search_returns_them():
    entries = tv_index()
    by_title = {e["title"]: e for e in entries}
    assert "Film disk cache" in by_title, "the film cache setting is not in the TV search index"
    assert by_title["Film disk cache"]["help"], "the film cache setting has no help text"
    for query in ("cache", "film cache", "FILM CACHE", "usb stick", "plays smoothly"):
        assert any(e["title"] == "Film disk cache" for e in entries if tv_matches(e, query)), query
    # the stream cache settings of the Films section are found by "stream" too
    for title in ("Few-streams fallback", "Stream addon address"):
        assert title in by_title
        assert any(e["title"] == title for e in entries if tv_matches(e, "stream")), title
