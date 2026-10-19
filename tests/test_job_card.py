"""Mapping della posizione "Top X%" verso la classe del badge."""
import pytest

from ui.components.job_card import top_badge_class


@pytest.mark.parametrize("share, expected", [
    (1, "junto-badge--top"),
    (10, "junto-badge--top"),
    (10.5, "junto-badge--mid"),
    (30, "junto-badge--mid"),
    (31, "junto-badge--muted"),
    (100, "junto-badge--muted"),
])
def test_top_badge_class_thresholds(share, expected):
    assert top_badge_class(share) == expected
