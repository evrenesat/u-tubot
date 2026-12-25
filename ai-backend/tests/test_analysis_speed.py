"""One `analysis_speed` setting for transcription and picture analysis (fast / balanced / accurate)."""

from __future__ import annotations

import pytest

from utubot import speed
from utubot.config import UserPolicy
from utubot.settings import SECTION_FIELDS


def test_speed_values_and_the_default_are_the_three_named_ones():
    assert speed.SPEEDS == ("fast", "balanced", "accurate")
    assert speed.DEFAULT == "balanced"
    assert UserPolicy().analysis_speed == "balanced"
    assert SECTION_FIELDS["analysis"] == ("analysis_speed",)


@pytest.mark.parametrize("value", [None, "", "slow", "FAST"])
def test_an_unknown_value_falls_back_to_balanced(value):
    assert speed.clean(value) == "balanced"


def test_balanced_keeps_every_limit_as_it_is():
    assert speed.chunk_limit("balanced", 600) == 600
    assert speed.relisten("balanced", True) is True
    assert speed.frame_interval("balanced", 30, 10, 600) == 30


def test_fast_takes_larger_chunks_and_never_relistens():
    assert speed.chunk_limit("fast", 600) == 900
    assert speed.chunk_limit("fast", 0) == 0
    assert speed.relisten("fast", True) is False


def test_accurate_takes_smaller_chunks_with_a_floor_and_keeps_the_relisten():
    assert speed.chunk_limit("accurate", 600) == 300
    assert speed.chunk_limit("accurate", 90) == 60
    assert speed.chunk_limit("accurate", 0) == 0
    assert speed.relisten("accurate", True) is True
    assert speed.relisten("accurate", False) is False


def test_frame_interval_follows_the_speed_within_the_allowed_range():
    assert speed.frame_interval("fast", 30, 10, 600) == 60
    assert speed.frame_interval("accurate", 30, 10, 600) == 15
    assert speed.frame_interval("accurate", 12, 10, 600) == 10
    assert speed.frame_interval("fast", 400, 10, 600) == 600


def test_vision_alias_is_the_speed_one_and_falls_back_to_balanced():
    assert speed.vision_model("fast", "big", "small", "huge") == "small"
    assert speed.vision_model("accurate", "big", "small", "huge") == "huge"
    assert speed.vision_model("balanced", "big", "small", "huge") == "big"
    assert speed.vision_model("fast", "big", "", "huge") == "big"
    assert speed.vision_model("accurate", "big", "small", "") == "big"


def test_the_policy_rejects_a_speed_that_is_not_named():
    with pytest.raises(ValueError):
        UserPolicy(analysis_speed="slow")
