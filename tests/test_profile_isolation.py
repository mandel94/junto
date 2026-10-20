"""
Isolamento dei profili: un profilo non vede annunci, voti o modelli di un altro.
Usa il DB reale dentro transazioni che vengono SEMPRE annullate. Saltati se il DB non c'è.
"""
import pytest

from ranking.freshness import freshness_clause  # noqa: F401  (import check)
from ranking.scorer import candidate_job_ids

VECTOR = "[" + ",".join(["0.1"] * 768) + "]"


@pytest.fixture
def cur():
    try:
        from db.connection import get_connection
        conn = get_connection()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database non raggiungibile: {exc}")
    cursor = conn.cursor()
    try:
        yield cursor
    finally:
        conn.rollback()
        conn.close()


def _new_profile(cur, name: str) -> int:
    cur.execute(
        """
        INSERT INTO user_profile (name, onboarding_answers, profile_text, profile_embedding, model_phase)
        VALUES (%s, '{}', 'test', %s::vector, 'rocchio') RETURNING id
        """,
        (name, VECTOR),
    )
    return cur.fetchone()[0]


def _job_for(cur, profile_id: int, ext: str) -> int:
    cur.execute(
        """
        INSERT INTO jobs (source, external_id, title, date_posted, scraped_at, last_seen_at, embedding)
        VALUES ('test', %s, 'iso job', current_date, now(), now(), %s::vector) RETURNING id
        """,
        (ext, VECTOR),
    )
    job_id = cur.fetchone()[0]
    cur.execute(
        "INSERT INTO profile_jobs (profile_id, job_id, found_at, last_seen_at) VALUES (%s, %s, now(), now())",
        (profile_id, job_id),
    )
    return job_id


def test_profile_does_not_see_other_profiles_jobs(cur):
    a = _new_profile(cur, "__iso_a")
    b = _new_profile(cur, "__iso_b")
    only_a = _job_for(cur, a, "__iso_only_a")
    assert only_a in candidate_job_ids(cur, a)
    assert only_a not in candidate_job_ids(cur, b)


def test_ratings_of_one_profile_do_not_hide_jobs_for_another(cur):
    a = _new_profile(cur, "__iso_a2")
    b = _new_profile(cur, "__iso_b2")
    shared = _job_for(cur, a, "__iso_shared")
    cur.execute("INSERT INTO profile_jobs (profile_id, job_id, found_at, last_seen_at) VALUES (%s, %s, now(), now())", (b, shared))
    cur.execute("INSERT INTO feedback (job_id, profile_id, rating, rated_at) VALUES (%s, %s, 5, now())", (shared, a))
    assert shared not in candidate_job_ids(cur, a)   # A l'ha già valutato
    assert shared in candidate_job_ids(cur, b)       # B no: l'annuncio è ancora suo da valutare


def test_checkpoints_are_per_profile(cur):
    a = _new_profile(cur, "__iso_a3")
    b = _new_profile(cur, "__iso_b3")
    cur.execute(
        "INSERT INTO model_checkpoints (profile_id, feedback_count, model_blob, val_ndcg) VALUES (%s, 1, %s, 0.9)",
        (a, bytes([0])),
    )
    from ranking.scorer import _load_lgbm_blob
    assert _load_lgbm_blob(cur.connection, b) is None
    assert _load_lgbm_blob(cur.connection, a) is not None
