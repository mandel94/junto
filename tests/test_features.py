"""Feature di seniority per il ranking LightGBM."""
import pytest

from ranking.features import seniority_match


@pytest.mark.parametrize("tags, target, expected", [
    ({"seniority_level": "senior"}, "senior", 1),
    ({"seniority_level": "junior"}, "senior", 0),
    ({"seniority_level": "lead"}, "exec", 0),
    ({"seniority_level": "c_level"}, "exec", 1),
    ({"seniority_level": "unspecified"}, "mid", -1),
    (None, "mid", -1),
    ({"seniority_level": "lead"}, None, -1),
    ('{"seniority_level": "mid"}', "mid", 1),   # tag salvati come stringa JSON
    ("non-json", "mid", -1),
])
def test_seniority_match(tags, target, expected):
    assert seniority_match(tags, target) == expected
