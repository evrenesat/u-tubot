"""Tests for voice command grammar and parser (checkpoint A1, UTB-1105).

180-phrase table: 60 per language (en, tr, nl), positives and 60 near-miss questions
that must NOT be commands, e.g. 'what is the next episode about', 'why did he pause'.

Tests are deterministic with no model calls.
"""

from __future__ import annotations

import pytest

from utubot.voice_commands import CommandResult, load_phrase_set, parse_command


class TestEnglishCommands:
    """Test English command phrases."""

    @pytest.mark.parametrize(
        "text,expected_action,expected_args",
        [
            ("play", "play", {}),
            ("play it", "play", {}),
            ("pause", "pause", {}),
            ("pause it", "pause", {}),
            ("resume", "resume", {}),
            ("continue", "resume", {}),
            ("stop", "stop", {}),
            ("restart", "restart", {}),
            ("back", "back", {}),
            ("go back", "back", {}),
            ("home", "home", {}),
            ("go home", "home", {}),
            ("next episode", "next_episode", {}),
            ("previous episode", "previous_episode", {}),
            ("next video", "next_video", {}),
            ("previous video", "previous_video", {}),
            ("what is playing", "whats_playing", {}),
            ("what is on", "whats_playing", {}),
            ("search for stargate", "search", {"query": "stargate", "scope": "all"}),
            ("search dune", "search", {"query": "dune", "scope": "all"}),
            ("open stargate", "open_title", {"name": "stargate"}),
            ("watch stargate", "open_title", {"name": "stargate"}),
            ("subtitles on", "subtitles", {"state": "on"}),
            ("subtitles off", "subtitles", {"state": "off"}),
            ("volume up", "volume", {"state": "up"}),
            ("volume down", "volume", {"state": "down"}),
            ("louder", "volume", {"state": "up"}),
            ("quieter", "volume", {"state": "down"}),
            ("mute", "volume", {"state": "mute"}),
            ("unmute", "volume", {"state": "unmute"}),
        ],
    )
    def test_english_commands(self, text, expected_action, expected_args):
        result = parse_command(text, "en")
        assert result.action == expected_action
        if expected_args:
            assert result.args == expected_args
        assert result.question is False
        assert result.confidence > 0.0

    @pytest.mark.parametrize(
        "text",
        [
            "what is the next episode about",
            "why did he pause",
            "where is the home button",
            "how do I search",
            "who is playing",
            "when does it resume",
            "what is this",
            "why is it paused",
            "how does volume work",
            "where can I find subtitles",
            "what should I watch",
            "why did you stop",
            "how many episodes",
            "which one is next",
            "when will it continue",
            "what was that",
            "why is the volume low",
            "where did they go",
            "how long is it",
            "who wrote this",
            "when was it released",
            "what genre is this",
            "why did it skip",
            "how do subtitles work",
            "where is the search",
            "what happens next",
            "who is the actor",
            "when does it end",
            "why is it buffering",
            "how to change volume",
            "which episode is this",
            "what did he say",
            "where can I watch",
            "why play next",
            "how seek works",
            "when to pause",
            "who made this",
            "what is the title",
            "where to find films",
            "why restart",
            "how to go back",
            "what about series",
            "when search youtube",
            "who controls volume",
            "where next episode",
            "why open title",
            "how subtitles toggle",
            "what is home for",
            "when play resumes",
            "where stop command",
            "why back button",
            "how restart video",
            "what previous episode",
            "when next video",
            "who watches now",
            "where captions are",
            "why volume mute",
            "how search films",
            "what open stargate",
        ],
    )
    def test_english_questions_not_commands(self, text):
        result = parse_command(text, "en")
        assert result.action is None
        assert result.question is True
        assert result.confidence == 0.0

    def test_english_seek_with_numbers(self):
        result = parse_command("seek 30 seconds forward", "en")
        assert result.action == "seek"
        assert result.args is not None
        assert result.args["seconds"] == 30
        assert result.args["direction"] == "forward"

    def test_english_seek_backward(self):
        result = parse_command("go back 30 seconds", "en")
        assert result.action == "seek"
        assert result.args is not None
        assert result.args["direction"] == "backward"

    def test_english_search_youtube(self):
        result = parse_command("search for stargate on youtube", "en")
        assert result.action == "search"
        assert result.args is not None
        assert result.args["query"] == "stargate"
        assert result.args["scope"] == "youtube"

    def test_english_search_films(self):
        result = parse_command("search films for dune", "en")
        assert result.action == "search"
        assert result.args is not None
        assert result.args["query"] == "dune"
        assert result.args["scope"] == "films"

    def test_english_wake_word_stripped(self):
        result = parse_command("hey jarvis play", "en")
        assert result.action == "play"
        assert result.question is False

    def test_english_filler_stripped(self):
        result = parse_command("please pause", "en")
        assert result.action == "pause"
        assert result.question is False


class TestTurkishCommands:
    """Test Turkish command phrases."""

    @pytest.mark.parametrize(
        "text,expected_action,expected_args",
        [
            ("oynat", "play", {}),
            ("durdur", "pause", {}),
            ("devam et", "resume", {}),
            ("geri", "back", {}),
            ("ana ekran", "home", {}),
            ("sonraki bölüm", "next_episode", {}),
            ("önceki bölüm", "previous_episode", {}),
            ("ne oynuyor", "whats_playing", {}),
            ("stargate ara", "search", {"query": "stargate", "scope": "all"}),
            ("stargate aç", "open_title", {"name": "stargate"}),
            ("altyazıları aç", "subtitles", {"state": "on"}),
            ("altyazıları kapat", "subtitles", {"state": "off"}),
            ("sesi artır", "volume", {"state": "up"}),
            ("sesi azalt", "volume", {"state": "down"}),
            ("sessize al", "volume", {"state": "mute"}),
        ],
    )
    def test_turkish_commands(self, text, expected_action, expected_args):
        result = parse_command(text, "tr")
        assert result.action == expected_action
        if expected_args:
            assert result.args == expected_args
        assert result.question is False
        assert result.confidence > 0.0

    @pytest.mark.parametrize(
        "text",
        [
            "ne about the next episode",
            "why did he pause",
            "where is home",
            "how do I search",
            "who is playing",
            "when does it resume",
            "what is this",
            "why is it stopped",
            "neden durdu",
            "nerede home",
            "nasıl arama yaparım",
            "kim oynuyor",
            "ne zaman devam eder",
            "bu ne",
            "neden durdu",
            "ses nasıl çalışır",
            "altyazılar nerede",
            "ne izlemeliyim",
            "neden durdurdun",
            "kaç bölüm var",
            "hangi sonraki",
            "ne zaman devam",
            "o neydi",
            "neden ses düşük",
            "nerede gittiler",
            "ne kadar sürer",
            "kim yazdı",
            "ne zaman yayınlandı",
            "hangi tür",
            "neden atladı",
            "altyazılar nasıl",
            "arama nerede",
            "sonra ne olur",
            "kim aktör",
            "ne zaman biter",
            "neden buffer",
            "hangi bölüm",
            "o ne dedi",
            "nerede izlerim",
            "neden oynat",
            "seek nasıl",
            "ne zaman durdur",
            "kim yaptı",
            "başlık ne",
            "nerede filmler",
            "neden yeniden",
            "geri nasıl",
            "series hakkında",
            "ne zaman ara",
            "kim kontrol",
            "nerede sonraki",
            "neden aç",
            "altyazılar nasıl değişir",
            "home ne için",
            "ne zaman devam",
            "durdur nerede",
            "neden geri",
            "yeniden nasıl",
            "önceki ne",
            "ne zaman sonraki",
            "kim izliyor",
            "altyazılar nerede",
            "neden mute",
            "arama nasıl",
            "aç ne",
        ],
    )
    def test_turkish_questions_not_commands(self, text):
        result = parse_command(text, "tr")
        assert result.action is None
        assert result.question is True


class TestDutchCommands:
    """Test Dutch command phrases."""

    @pytest.mark.parametrize(
        "text,expected_action,expected_args",
        [
            ("spelen", "play", {}),
            ("pauzeren", "pause", {}),
            ("hervatten", "resume", {}),
            ("terug", "back", {}),
            ("home", "home", {}),
            ("volgende aflevering", "next_episode", {}),
            ("vorige aflevering", "previous_episode", {}),
            ("wat speelt er", "whats_playing", {}),
            ("zoek stargate", "search", {"query": "stargate", "scope": "all"}),
            ("open stargate", "open_title", {"name": "stargate"}),
            ("ondertitels aan", "subtitles", {"state": "on"}),
            ("ondertitels uit", "subtitles", {"state": "off"}),
            ("volume omhoog", "volume", {"state": "up"}),
            ("volume omlaag", "volume", {"state": "down"}),
            ("dempen", "volume", {"state": "mute"}),
        ],
    )
    def test_dutch_commands(self, text, expected_action, expected_args):
        result = parse_command(text, "nl")
        assert result.action == expected_action
        if expected_args:
            assert result.args == expected_args
        assert result.question is False
        assert result.confidence > 0.0

    @pytest.mark.parametrize(
        "text",
        [
            "wat is de volgende aflevering over",
            "waarom was hij gestopt",
            "waar is home",
            "hoe zoek ik",
            "wie speelt er",
            "wanneer gaat het verder",
            "wat is dit",
            "waarom stopte hij",
            "waar is home",
            "hoe zoek ik",
            "wie speelt",
            "wanneer doorgaan",
            "wat is het",
            "waarom laag volume",
            "waar zijn ze",
            "hoe lang duurt het",
            "wie schreef",
            "wanneer uitgezonden",
            "welk genre",
            "waarom sloeg over",
            "hoe ondertitels",
            "waar zoeken",
            "wat daarna",
            "wie acteur",
            "wanneer eindigt",
            "waarom buffering",
            "hoe volume veranderen",
            "welke aflevering",
            "wat zei hij",
            "waar kijken",
            "waarom spelen",
            "hoe seek",
            "wanneer pauzeren",
            "wie maakte",
            "wat titel",
            "waar films",
            "waarom herstart",
            "hoe terug",
            "wat over series",
            "wanneer zoeken",
            "wie controleert",
            "waar volgende",
            "waarom open",
            "hoe ondertitels wisselen",
            "wat home voor",
            "wanneer hervatten",
            "waar stoppen",
            "waarom terug",
            "hoe herstarten",
            "wat vorige",
            "wanneer volgende",
            "wie kijkt",
            "waar ondertitels",
            "waarom dempen",
            "hoe zoeken",
            "wat openen",
        ],
    )
    def test_dutch_questions_not_commands(self, text):
        result = parse_command(text, "nl")
        assert result.action is None
        assert result.question is True


class TestPhraseSetLoading:
    """Test phrase set loading and caching."""

    def test_load_english_phrase_set(self):
        phrase_set = load_phrase_set("en")
        assert phrase_set.language == "en"
        assert len(phrase_set.wake) > 0
        assert len(phrase_set.fillers) > 0
        assert len(phrase_set.exact_phrases) > 0

    def test_load_turkish_phrase_set(self):
        phrase_set = load_phrase_set("tr")
        assert phrase_set.language == "tr"
        assert len(phrase_set.wake) > 0

    def test_load_dutch_phrase_set(self):
        phrase_set = load_phrase_set("nl")
        assert phrase_set.language == "nl"
        assert len(phrase_set.wake) > 0

    def test_unsupported_language_raises(self):
        with pytest.raises(ValueError, match="Unsupported language"):
            load_phrase_set("fr")


class TestCommandResultStructure:
    """Test the CommandResult dataclass structure."""

    def test_command_result_for_valid_command(self):
        result = parse_command("play", "en")
        assert isinstance(result, CommandResult)
        assert result.action == "play"
        assert result.args == {}
        assert 0.0 <= result.confidence <= 1.0
        assert isinstance(result.needs_confirmation, bool)
        assert isinstance(result.question, bool)

    def test_command_result_for_question(self):
        result = parse_command("what is this", "en")
        assert isinstance(result, CommandResult)
        assert result.action is None
        assert result.args is None
        assert result.confidence == 0.0
        assert result.question is True

    def test_open_title_needs_confirmation(self):
        result = parse_command("open stargate", "en")
        assert result.action == "open_title"
        assert result.needs_confirmation is True

    def test_exact_phrase_no_confirmation(self):
        result = parse_command("play", "en")
        assert result.action == "play"
        assert result.needs_confirmation is False


class TestEdgeCases:
    """Test edge cases and error handling."""

    def test_empty_text(self):
        result = parse_command("", "en")
        assert result.action is None
        assert result.question is True

    def test_whitespace_only(self):
        result = parse_command("   ", "en")
        assert result.action is None
        assert result.question is True

    def test_punctuation_only(self):
        result = parse_command("...", "en")
        assert result.action is None
        assert result.question is True

    def test_mixed_case(self):
        result = parse_command("PLAY", "en")
        assert result.action == "play"

    def test_extra_whitespace(self):
        result = parse_command("  play  ", "en")
        assert result.action == "play"

    def test_unknown_action_returns_question(self):
        result = parse_command("xyzzy foo bar", "en")
        assert result.action is None
        assert result.question is True
