"""Test unitari offline per ranking/selector.py e ranking/rocchio.py."""
from unittest.mock import MagicMock

import numpy as np

from ranking import rocchio, selector


def test_build_digest_empty_and_small_pool(monkeypatch):
    monkeypatch.setattr(selector, "get_scores", lambda pid: {})
    assert selector.build_digest(1, n=10) == []

    monkeypatch.setattr(selector, "get_scores", lambda pid: {1: 0.9, 2: 0.5, 3: 0.1})
    digest = selector.build_digest(1, n=10, epsilon=0.2, exploration_offset=50)
    assert set(digest) == {1, 2, 3}


def test_build_digest_exploit_explore_proportions(monkeypatch):
    scores = {jid: 1.0 - jid * 0.001 for jid in range(1, 101)}
    monkeypatch.setattr(selector, "get_scores", lambda pid: scores)

    digest = selector.build_digest(1, n=10, epsilon=0.2, exploration_offset=50)
    assert len(digest) == 10
    top_8 = set(range(1, 9))
    assert top_8.issubset(set(digest))
    explore_2 = set(digest) - top_8
    assert len(explore_2) == 2
    assert all(jid >= 51 for jid in explore_2)


def test_rocchio_update_moves_toward_positive_away_from_negative(monkeypatch):
    seed = [1.0, 0.0]
    pos = [0.0, 1.0]
    neg = [1.0, -1.0]

    cur = MagicMock()
    cur.fetchone.return_value = (seed,)
    # Ordine query in update_profile_embedding: pos, neg, like_reason, dislike_reason
    cur.fetchall.side_effect = [
        [(pos,)],
        [(neg,)],
        [],
        [],
    ]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    monkeypatch.setattr(rocchio, "get_connection", lambda: conn)
    monkeypatch.setattr(rocchio, "vec_to_list", lambda v: list(v))
    monkeypatch.setattr(rocchio, "_load_rocchio_config",
                        lambda: {"alpha": 1.0, "beta": 0.8, "gamma": 0.5, "delta": 0.8, "epsilon": 0.5})

    new_vec = rocchio.update_profile_embedding(1)

    assert np.isclose(np.linalg.norm(new_vec), 1.0)
    # Componente y positiva: attratta verso pos e respinta da neg
    assert new_vec[1] > 0.5
    assert conn.commit.called
