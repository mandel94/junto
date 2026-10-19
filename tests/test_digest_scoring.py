"""Punteggio "Top X%" calcolato dalla posizione nel pool degli annunci in attesa."""
from ui.pages.digest import _enrich_with_score


def test_top_share_is_position_in_pool():
    scores = {1: 0.9, 2: 0.5, 3: 0.7, 4: 0.1}
    jobs = [{"id": 1}, {"id": 4}, {"id": 9}]
    _enrich_with_score(jobs, scores)
    assert jobs[0]["top_share"] == 25.0    # il migliore su 4 → top 25%
    assert jobs[1]["top_share"] == 100.0   # il peggiore → top 100%
    assert jobs[2]["top_share"] is None    # senza punteggio


def test_top_share_handles_empty_pool():
    jobs = [{"id": 1}]
    _enrich_with_score(jobs, {})
    assert jobs[0]["top_share"] is None
