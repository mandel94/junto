"""Percentuale assoluta di corrispondenza al profilo (0-100%) per Rocchio e LightGBM."""
import pytest

from ranking.scorer import score_to_match_pct
from ui.pages.digest import _enrich_with_score


@pytest.mark.parametrize("score, expected", [
    (0.0, 0),
    (-0.2, 0),
    (0.426, 43),
    (0.75, 75),
    (0.92, 92),
    (1.0, 100),
    (1.2, 100),
])
def test_score_to_match_pct_rocchio(score, expected):
    assert score_to_match_pct(score, model_phase="rocchio") == expected


@pytest.mark.parametrize("score, expected", [
    (-1.5, 0),
    (-1.0, 0),
    (-0.5, 25),
    (0.0, 50),
    (0.5, 75),
    (1.0, 100),
    (1.4, 100),
])
def test_score_to_match_pct_lgbm(score, expected):
    assert score_to_match_pct(score, model_phase="lgbm") == expected


def test_match_pct_is_absolute_and_independent_of_pool_size():
    small_pool = {1: 0.84}
    large_pool = {1: 0.84, 2: 0.99, 3: 0.98, 4: 0.97, 5: 0.10}

    jobs_small = [{"id": 1}]
    jobs_large = [{"id": 1}, {"id": 5}, {"id": 99}]

    _enrich_with_score(jobs_small, small_pool, model_phase="rocchio")
    _enrich_with_score(jobs_large, large_pool, model_phase="rocchio")

    assert jobs_small[0]["match_pct"] == 84
    assert jobs_large[0]["match_pct"] == 84
    assert jobs_large[1]["match_pct"] == 10
    assert jobs_large[2]["match_pct"] is None


def test_enrich_with_score_lgbm_phase_and_empty_pool():
    jobs = [{"id": 1}, {"id": 2}]
    _enrich_with_score(jobs, {1: 0.5, 2: -0.5}, model_phase="lgbm")
    assert jobs[0]["match_pct"] == 75
    assert jobs[1]["match_pct"] == 25

    empty_jobs = [{"id": 1}]
    _enrich_with_score(empty_jobs, {}, model_phase="rocchio")
    assert empty_jobs[0]["match_pct"] is None
