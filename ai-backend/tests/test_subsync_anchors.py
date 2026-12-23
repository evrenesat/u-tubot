"""Text anchors of the subtitle auto-sync (method T): normalise, the 3-gram index, `text_anchors`.

The film is a synthetic talk (`tests/synth_speech.py`). The ASR words are what the fake Whisper server
answers for it, with its real flaws, in 30 s chunks; the subtitle is the talk's phrases shifted by
`SHIFT_S`.
"""

from __future__ import annotations

import statistics

import pytest

from tests.synth_speech import make_timeline, phrases, whisper_answer
from utubot.captions.engines import parse_verbose_json
from utubot.captions.types import Cue, Word
from utubot.films import clean_cue
from utubot.subsync import (
    DELTA_BIN_S,
    DELTA_KEEP_S,
    MAX_GRAM_CUES,
    TextAnchor,
    _confirm,
    cue_tokens,
    gram_index,
    normalize,
    strip_sdh,
    text_anchors,
)

DURATION_S = 300.0
SEED = 7
SHIFT_S = 2.4
CHUNK_S = 30.0
COVERAGE_FLOOR = 0.8
MEDIAN_ERROR_CEIL_S = 0.2
MIN_PHRASE_WORDS = 3


def _cue(start: float, end: float, text: str) -> Cue:
    return Cue(start, end, [text])


def _asr_words(truth: list[Word], duration_s: float, mode: str = "flag") -> list[Word]:
    words: list[Word] = []
    start = 0.0
    while start < duration_s:
        end = min(start + CHUNK_S, duration_s)
        body = whisper_answer(truth, start, end, mode)
        result = parse_verbose_json(body, end - start, True)
        words.extend(Word(w.start + start, w.end + start, w.text) for w in result.words)
        start = end
    return words


@pytest.fixture(scope="module")
def truth() -> list[Word]:
    return make_timeline(SEED, DURATION_S)


@pytest.fixture(scope="module")
def film_words(truth: list[Word]) -> list[Word]:
    return _asr_words(truth, DURATION_S)


@pytest.fixture(scope="module")
def shifted_cues(truth: list[Word]) -> list[Cue]:
    return [
        _cue(group[0].start + SHIFT_S, group[-1].end + SHIFT_S, " ".join(w.text for w in group))
        for group in phrases(truth)
    ]


class TestNormalize:
    def test_lower_case_and_no_diacritics(self):
        assert normalize("Příliš ŽLUŤOUČKÝ kůň!") == ["prilis", "zlutoucky", "kun"]

    def test_punctuation_and_underscores_split_words(self):
        assert normalize("it's a_test, -- ok") == ["it", "s", "a", "test", "ok"]

    def test_empty(self):
        assert normalize("  ... ") == []


class TestStripSdh:
    @pytest.mark.parametrize(
        ("raw", "kept"),
        [
            ("[door slams] Get out.", "Get out."),
            ("(sighs) I know.", "I know."),
            ("JOHN: Where were you?", "Where were you?"),
            ("\u266a la la la \u266a", "la la la"),
            ("- Yes, sir.\n- No, ma'am.", "Yes, sir. No, ma'am."),
            ("<i>Watch the road.</i>", "Watch the road."),
            ("{\\an8}Top line", "Top line"),
        ],
    )
    def test_sdh_and_markup_are_removed(self, raw: str, kept: str):
        assert strip_sdh(raw) == kept

    def test_only_sdh_leaves_no_tokens(self):
        assert cue_tokens(_cue(0.0, 1.0, "[door slams]")) == []
        assert cue_tokens(_cue(0.0, 1.0, "\u266a\u266a")) == []

    def test_clean_cue_agrees_on_markup(self):
        assert clean_cue("<i>Watch</i>\nthe road") == "Watch the road"


class TestSpeakerAndCaptionLines:
    @pytest.mark.parametrize(
        ("lines", "tokens"),
        [
            (["JOHN: Where were you?", "MARY: At home."], ["where", "were", "you", "at", "home"]),
            (["- JOHN: Go.", "- MARY: Away now."], ["go", "away", "now"]),
            (["JOHN: Go. - MARY: Away now."], ["go", "away", "now"]),
            (["JOSÉ: Hola.", "ÉLISE: Bonjour."], ["hola", "bonjour"]),
            (["MAN #1: Yes.", "WOMAN 2: No."], ["yes", "no"]),
            (["[door", "slams] Get out."], ["get", "out"]),
            (["(sighs", "heavily) I know."], ["i", "know"]),
            (["Note: this is it."], ["note", "this", "is", "it"]),
        ],
    )
    def test_cue_tokens_strip_speakers_and_captions_on_every_line(self, lines, tokens):
        assert cue_tokens(Cue(0.0, 1.0, lines)) == tokens

    def test_two_speakers_anchor_on_their_speech(self, truth):
        group = phrases(truth)[10]
        half = len(group) // 2
        first = " ".join(w.text for w in group[:half])
        second = " ".join(w.text for w in group[half:])
        cues = [
            Cue(
                group[0].start + SHIFT_S,
                group[-1].end + SHIFT_S,
                [f"JOHN: {first}", f"MARY: {second}"],
            )
        ]
        anchors = text_anchors(_asr_words(truth, DURATION_S), cues)
        assert len(anchors) == 1
        assert abs(anchors[0].delta - SHIFT_S) <= MEDIAN_ERROR_CEIL_S

    @pytest.mark.parametrize("prefix", ["- JOHN: ", "JOSÉ: ", "MAN #1: "])
    def test_speaker_prefixes_do_not_shift_the_anchor(self, truth, prefix):
        group = phrases(truth)[12]
        text = " ".join(w.text for w in group)
        cues = [Cue(group[0].start + SHIFT_S, group[-1].end + SHIFT_S, [prefix + text])]
        anchors = text_anchors(_asr_words(truth, DURATION_S), cues)
        assert len(anchors) == 1
        assert abs(anchors[0].delta - SHIFT_S) <= MEDIAN_ERROR_CEIL_S

    def test_caption_spanning_two_lines_anchors(self, truth):
        group = phrases(truth)[14]
        half = len(group) // 2
        first = " ".join(w.text for w in group[:half])
        second = " ".join(w.text for w in group[half:])
        cues = [
            Cue(
                group[0].start + SHIFT_S,
                group[-1].end + SHIFT_S,
                ["[door slams", "loudly] " + first, second + " (sighs)"],
            )
        ]
        anchors = text_anchors(_asr_words(truth, DURATION_S), cues)
        assert len(anchors) == 1
        assert abs(anchors[0].delta - SHIFT_S) <= MEDIAN_ERROR_CEIL_S

    def test_mid_line_speaker_does_not_pollute_the_tokens(self):
        assert "mary" not in cue_tokens(Cue(0.0, 1.0, ["- JOHN: Go. - MARY: Away now."]))


class TestGramIndex:
    def test_keeps_grams_of_at_most_max_cues(self):
        per_cue = [["a", "b", "c", "d"], ["b", "c", "d", "e"], ["x", "b", "c", "d"]]
        index = gram_index(per_cue)
        assert ("b", "c", "d") not in index  # in three cues
        assert ("a", "b", "c") in index
        assert index[("a", "b", "c")] == [(0, 0)]

    def test_limit_is_two_cues(self):
        assert MAX_GRAM_CUES == 2
        per_cue = [["p", "q", "r"], ["p", "q", "r"]]
        assert ("p", "q", "r") in gram_index(per_cue)


class TestConfirm:
    def test_confirms_a_near_match(self):
        cue = ["one", "two", "three", "four"]
        film = ["zero", "one", "two", "three", "fore", "five"]
        ratio, cue_at, film_at = _confirm(cue, film, 1)
        assert ratio >= 0.7 and cue_at == 0 and film_at == 1

    def test_refuses_a_weak_match(self):
        assert _confirm(["one", "two", "three"], ["one", "x", "y", "z"], 0) is None


class TestTextAnchors:
    def test_most_phrases_give_an_anchor_at_the_shift(self, truth, film_words, shifted_cues):
        anchors = text_anchors(film_words, shifted_cues)
        by_cue = {a.cue: a for a in anchors}
        eligible = [i for i, g in enumerate(phrases(truth)) if len(g) >= MIN_PHRASE_WORDS]
        covered = [i for i in eligible if i in by_cue]
        assert len(covered) / len(eligible) >= COVERAGE_FLOOR
        errors = [abs(by_cue[i].delta - SHIFT_S) for i in covered]
        assert statistics.median(errors) <= MEDIAN_ERROR_CEIL_S

    def test_anchor_fields(self, shifted_cues, film_words):
        anchors = text_anchors(film_words, shifted_cues)
        assert anchors
        for a in anchors:
            assert isinstance(a, TextAnchor)
            assert a.sub_s == shifted_cues[a.cue].start
            assert a.ratio >= 0.7

    def test_no_words_no_anchors(self, shifted_cues):
        assert text_anchors([], shifted_cues) == []

    def test_sdh_only_and_short_cues_give_no_anchor(self, truth, shifted_cues):
        words = _asr_words(truth, DURATION_S)
        short = _cue(10.0, 11.0, "Yes.")
        sdh = _cue(12.0, 13.0, "[door slams]")
        anchors = text_anchors(words, [short, sdh])
        assert anchors == []

    def test_sdh_and_markup_cue_still_anchors_on_its_speech(self, truth):
        group = phrases(truth)[10]
        text = f"[door slams] <i>{' '.join(w.text for w in group)}</i> (sighs)"
        cues = [_cue(group[0].start + SHIFT_S, group[-1].end + SHIFT_S, text)]
        anchors = text_anchors(_asr_words(truth, DURATION_S), cues)
        assert len(anchors) == 1
        assert abs(anchors[0].delta - SHIFT_S) <= MEDIAN_ERROR_CEIL_S

    def test_repeated_line_gives_no_anchor(self, truth):
        groups = phrases(truth)
        repeated = "Yes, sir, we will go now"
        spoken_at = [3, 9, 15]
        cues = [
            _cue(g[0].start + SHIFT_S, g[-1].end + SHIFT_S, " ".join(w.text for w in g))
            for g in groups
        ]
        for i in spoken_at:
            cues[i] = _cue(cues[i].start, cues[i].end, repeated)
        for i in spoken_at[1:]:
            cues.append(_cue(cues[0].start + i, cues[0].end + i, repeated))
        film = _asr_words(truth, DURATION_S)
        for i in spoken_at:
            film.append(Word(groups[i][0].start, groups[i][-1].end, "yes sir we will go now"))
        anchors = text_anchors(film, cues)
        assert not {a.cue for a in anchors} & set(spoken_at)

    def test_a_single_repeated_line_in_two_cues_is_still_indexed(self):
        per_cue = [["yes", "sir", "we", "go"], ["yes", "sir", "we", "go"]]
        assert ("yes", "sir", "we") in gram_index(per_cue)

    def test_median_word_length_corrects_unmatched_first_words(self, truth):
        stretched = [
            Word(w.start, w.end + 1.0, w.text) if i % 4 == 0 else w for i, w in enumerate(truth)
        ]
        median_s = statistics.median(w.end - w.start for w in stretched)
        group = phrases(truth)[16]
        prefix_words = 2
        cues = [
            Cue(
                group[0].start + SHIFT_S,
                group[-1].end + SHIFT_S,
                ["zzq vrt " + " ".join(w.text for w in group)],
            )
        ]
        anchors = text_anchors(_asr_words(stretched, DURATION_S), cues)
        assert len(anchors) == 1
        expected = SHIFT_S + prefix_words * median_s
        assert abs(anchors[0].delta - expected) <= MEDIAN_ERROR_CEIL_S

    def test_common_delta_drops_far_anchors(self, truth, shifted_cues, film_words):
        anchors = text_anchors(film_words, shifted_cues)
        assert max(abs(a.delta - SHIFT_S) for a in anchors) <= DELTA_KEEP_S + DELTA_BIN_S

    def test_a_far_offset_is_found_anywhere_in_the_file(self, truth):
        far_shift = 600.0
        groups = phrases(truth)
        cues = [
            _cue(g[0].start + far_shift, g[-1].end + far_shift, " ".join(w.text for w in g))
            for g in groups
        ]
        anchors = text_anchors(_asr_words(truth, DURATION_S), cues)
        eligible = [i for i, g in enumerate(groups) if len(g) >= MIN_PHRASE_WORDS]
        covered = {a.cue for a in anchors} & set(eligible)
        assert len(covered) / len(eligible) >= COVERAGE_FLOOR
        assert abs(statistics.median(a.delta for a in anchors) - far_shift) <= MEDIAN_ERROR_CEIL_S
