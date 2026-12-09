"""Integrity guards for the activity-code registry.

Before this test existed, ``KNOWN_CODE_PATTERNS`` pointed codes ``1``, ``4``
and ``TRP`` at ``RIG_UP``, ``CORING`` and ``TRIPPING``, none of which were in
``CANONICAL_ACTIVITIES``. The exact-code strategy silently skipped them and the
row fell through to keyword or fuzzy guessing, so a DDR "Code 1 - Rig Up" or
"Code 4 - Coring" line was classified by its free text instead of its code.
"""

import pytest

from core.activity_mapper import (
    ActivityMapper,
    CANONICAL_ACTIVITIES,
    KNOWN_CODE_PATTERNS,
)
from core.combo_identity import DEFAULT_MAIN_LABELS


@pytest.fixture
def mapper():
    return ActivityMapper()


def test_every_known_code_targets_an_existing_canonical_activity():
    dangling = sorted(
        f"{code} -> {target}"
        for code, (target, _label) in KNOWN_CODE_PATTERNS.items()
        if target not in CANONICAL_ACTIVITIES
    )
    assert dangling == [], f"Codes point at missing canonical activities: {dangling}"


def test_every_ddr_main_code_has_a_known_pattern():
    missing = sorted(
        (code for code in DEFAULT_MAIN_LABELS if code not in KNOWN_CODE_PATTERNS),
        key=int,
    )
    assert missing == [], f"DDR main codes without a canonical mapping: {missing}"


@pytest.mark.parametrize("code", sorted(DEFAULT_MAIN_LABELS, key=int))
def test_every_ddr_main_code_resolves_by_code_not_by_guessing(mapper, code):
    result = mapper.map_activity(code, DEFAULT_MAIN_LABELS[code])
    assert result.method == "exact", (code, result.method, result.reason)
    assert result.canonical_id == KNOWN_CODE_PATTERNS[code][0]
    assert result.source_code == code
    assert result.confidence >= 0.95


def test_code_1_is_rig_up_even_with_misleading_text(mapper):
    result = mapper.map_activity("1", "Safety drill during rig move")
    assert result.canonical_id == "RIG_UP"
    assert result.method == "exact"
    assert result.is_npt is False


def test_code_4_is_coring(mapper):
    result = mapper.map_activity("4", "Cut core #1 4180-4198 m")
    assert result.canonical_id == "CORING"
    assert result.method == "exact"
    assert result.category == "Operations"


def test_trp_is_a_direction_neutral_trip(mapper):
    result = mapper.map_activity("TRP", "Tripping")
    assert result.canonical_id == "TRIPPING"
    assert result.category == "Trips"
    assert result.method == "exact"


def test_canonical_ids_are_self_consistent():
    for key, activity in CANONICAL_ACTIVITIES.items():
        assert activity.canonical_id == key
        if activity.is_npt:
            assert activity.npt_category, key
