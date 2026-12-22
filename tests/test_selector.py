"""Test unitari per i guardrail explore e le esclusioni titoli in ranking/selector.py e ranking/filters.py."""
from ranking import filters, selector


def test_explore_respects_geo_guardrail_and_allows_remote(monkeypatch):
    # 12 annunci: primi 4 exploit (Milano), 5..8 sopra p40 con località miste, 9..12 sotto p40
    scores = {
        1: 0.95, 2: 0.92, 3: 0.90, 4: 0.88,
        5: 0.85,   # Londra in sede -> escluso da explore
        6: 0.75,   # vuoto in sede -> escluso da explore
        7: 0.72,   # Milan in sede -> ammesso
        8: 0.71,   # Berlin ma is_remote=True -> ammesso
        9: 0.40,   # Parigi in sede -> escluso
        10: 0.45,  # Milano ma sotto p40 (p40 ~ 0.588) -> escluso
        11: 0.25,  # sotto min_similarity -> escluso
        12: 0.20,  # sotto min_similarity -> escluso
        13: 0.15,  # sotto min_similarity -> escluso
        14: 0.10,  # sotto min_similarity -> escluso
    }
    meta = {
        1: {"title": "Data Scientist", "location": "Milano, Italy", "is_remote": False},
        2: {"title": "ML Engineer", "location": "Milan, Italy", "is_remote": False},
        3: {"title": "AI Engineer", "location": "Milano", "is_remote": False},
        4: {"title": "Data Analyst", "location": "Milano", "is_remote": False},
        5: {"title": "Data Scientist", "location": "London, UK", "is_remote": False},
        6: {"title": "Data Scientist", "location": "", "is_remote": False},
        7: {"title": "Analytics Engineer", "location": "Milan, Lombardy, Italy", "is_remote": False},
        8: {"title": "AI Specialist", "location": "Berlin, Germany", "is_remote": True},
        9: {"title": "Data Engineer", "location": "Paris, France", "is_remote": False},
        10: {"title": "Data Analyst", "location": "Milano, Italy", "is_remote": False},
        11: {"title": "Data Analyst", "location": "Milano, Italy", "is_remote": False},
        12: {"title": "Data Analyst", "location": "Milano, Italy", "is_remote": False},
        13: {"title": "Data Analyst", "location": "Milano, Italy", "is_remote": False},
        14: {"title": "Data Analyst", "location": "Milano, Italy", "is_remote": False},
    }
    flt = filters.normalize({"cities": ["Milano"]})
    monkeypatch.setattr(selector, "_load_profile_and_jobs_meta", lambda pid, ids: (flt, meta))

    digest = selector.build_digest(1, n=7, epsilon=0.3, exploration_offset=4, min_similarity=0.35, scores=scores)

    # Exploit: top 4 (int(7 * 0.7) = 4 -> ids 1..4); Explore: solo {7, 8} superano geo + p40
    assert set(digest) == {1, 2, 3, 4, 7, 8}
    assert 5 not in digest
    assert 6 not in digest
    assert 9 not in digest
    assert 10 not in digest


def test_explore_enforces_min_similarity_and_40th_percentile(monkeypatch):
    scores = {
        1: 0.90, 2: 0.85, 3: 0.80, 4: 0.75,
        5: 0.45,  # >= 0.35 ma sotto 40° percentile (p40 di [0.20..0.90] = 0.57)
        6: 0.25,  # sotto min_similarity=0.35
        7: 0.20,  # sotto min_similarity=0.35
    }
    meta = {jid: {"title": "Data Role", "location": "Milano", "is_remote": False} for jid in scores}
    flt = filters.normalize({"cities": ["Milano"]})
    monkeypatch.setattr(selector, "_load_profile_and_jobs_meta", lambda pid, ids: (flt, meta))

    digest = selector.build_digest(1, n=6, epsilon=0.34, exploration_offset=3, min_similarity=0.35, scores=scores)

    # n_exploit = int(6 * 0.66) = 3 -> ids {1, 2, 3}; explore pool [4..7] scarta 5, 6, 7 e tiene solo 4
    assert set(digest) == {1, 2, 3, 4}


def test_excluded_title_keywords_apply_to_exploit_and_explore(monkeypatch):
    scores = {1: 0.99, 2: 0.90, 3: 0.85, 4: 0.70, 5: 0.65}
    meta = {
        1: {"title": "Stage Data Science", "location": "Milano", "is_remote": False},
        2: {"title": "Data Scientist", "location": "Milano", "is_remote": False},
        3: {"title": "ML Engineer", "location": "Milano", "is_remote": False},
        4: {"title": "Sales Manager AI", "location": "Milano", "is_remote": False},
        5: {"title": "Analytics Engineer", "location": "Milano", "is_remote": False},
    }
    flt = filters.normalize({"cities": ["Milano"], "excluded_title_keywords": ["stage", "sales"]})
    monkeypatch.setattr(selector, "_load_profile_and_jobs_meta", lambda pid, ids: (flt, meta))

    digest = selector.build_digest(1, n=5, epsilon=0.2, exploration_offset=2, min_similarity=0.35, scores=scores)

    assert 1 not in digest
    assert 4 not in digest
    assert set(digest) == {2, 3, 5}


def test_filters_clause_includes_excluded_title_keywords():
    sql, params = filters.filter_clause({"excluded_title_keywords": ["stage", "sales"]})
    assert "NOT (j.title ILIKE ANY(%s))" in sql
    assert ["%stage%", "%sales%"] in params


def test_build_digest_defaults_to_10_and_backfills_when_offset_slice_fails_p40(monkeypatch):
    # 60 annunci: con exploration_offset=50 lo slice [50..59] cade tutto sotto il 40° percentile.
    # Il digest deve comunque raggiungere 10 annunci completando da [8..49].
    scores = {jid: 0.95 - jid * 0.005 for jid in range(1, 61)}
    meta = {jid: {"title": "Data Scientist", "location": "Milano", "is_remote": False} for jid in scores}
    flt = filters.normalize({"cities": ["Milano"]})
    monkeypatch.setattr(selector, "_load_profile_and_jobs_meta", lambda pid, ids: (flt, meta))

    digest = selector.build_digest(1, epsilon=0.15, exploration_offset=50, min_similarity=0.35, scores=scores)

    assert len(digest) == 10
    assert len(set(digest)) == 10
    assert set(range(1, 11)) == set(digest)


def test_build_digest_lgbm_negative_scores_still_returns_10_jobs(monkeypatch):
    # In fase LightGBM i punteggi sono in [-1.0, 1.0]: non devono essere filtrati da min_similarity (coseno).
    scores = {jid: -0.42 - jid * 0.001 for jid in range(1, 54)}
    meta = {jid: {"title": "AI Engineer", "location": "Milano", "is_remote": False} for jid in scores}
    flt = filters.normalize({"cities": ["Milano"]})
    monkeypatch.setattr(selector, "_load_profile_and_jobs_meta", lambda pid, ids: (flt, meta))

    digest = selector.build_digest(
        1,
        n=10,
        epsilon=0.15,
        exploration_offset=50,
        min_similarity=0.35,
        scores=scores,
        score_phase="lgbm",
    )

    assert len(digest) == 10
    assert len(set(digest)) == 10
