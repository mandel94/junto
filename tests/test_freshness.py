"""
Filtro di freschezza e selezione dei candidati del digest.

Questi test usano il database reale ma lavorano dentro una transazione che viene
SEMPRE annullata: non lasciano righe. Se il database non è raggiungibile vengono saltati.
"""
import time
from datetime import date, timedelta

import pytest

from ranking.freshness import freshness_clause
from ranking.scorer import candidate_job_ids


def _pid(cur) -> int:
    """Profilo di riferimento per i test (il più vecchio, cioè quello attuale)."""
    cur.execute("SELECT MIN(id) FROM user_profile")
    return cur.fetchone()[0]


def _candidates(cur) -> list[int]:
    return candidate_job_ids(cur, _pid(cur))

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
        conn.rollback()   # mai commit: nessuna riga resta nel DB
        conn.close()


def _job(cur, ext_id, *, posted_days_ago=None, scraped_days_ago=0, seen_days_ago=0):
    """Inserisce un annuncio di prova con embedding. Restituisce l'id."""
    posted = None if posted_days_ago is None else date.today() - timedelta(days=posted_days_ago)
    cur.execute(
        """
        INSERT INTO jobs (source, external_id, title, date_posted, scraped_at, last_seen_at, embedding)
        VALUES ('test', %s, 'test job', %s,
                now() - make_interval(days => %s),
                now() - make_interval(days => %s),
                %s::vector)
        RETURNING id
        """,
        (ext_id, posted, scraped_days_ago, seen_days_ago, VECTOR),
    )
    job_id = cur.fetchone()[0]
    cur.execute(
        """
        INSERT INTO profile_jobs (profile_id, job_id, found_at, last_seen_at)
        VALUES (%s, %s, now() - make_interval(days => %s), now() - make_interval(days => %s))
        """,
        (_pid(cur), job_id, scraped_days_ago, seen_days_ago),
    )
    return job_id


def test_clause_reads_settings_and_has_defaults():
    sql, params = freshness_clause({"freshness": {"max_posting_age_days": 20, "max_unseen_days": 3}})
    assert params == (20, 3)
    assert "COALESCE(pj.last_seen_at, pj.found_at)" in sql
    assert freshness_clause({})[1] == (30, 7)


def test_fresh_recent_job_is_a_candidate(cur):
    jid = _job(cur, "__fresh_ok", posted_days_ago=2, seen_days_ago=0)
    assert jid in _candidates(cur)


def test_job_posted_more_than_30_days_ago_is_hidden(cur):
    jid = _job(cur, "__old_post", posted_days_ago=40, seen_days_ago=0)
    assert jid not in _candidates(cur)


def test_job_not_seen_for_a_week_is_hidden(cur):
    jid = _job(cur, "__not_seen", posted_days_ago=2, seen_days_ago=10)
    assert jid not in _candidates(cur)


def test_job_without_posting_date_uses_download_date(cur):
    recent = _job(cur, "__nodate_recent", posted_days_ago=None, scraped_days_ago=3, seen_days_ago=0)
    stale = _job(cur, "__nodate_stale", posted_days_ago=None, scraped_days_ago=40, seen_days_ago=0)
    ids = _candidates(cur)
    assert recent in ids
    assert stale not in ids


def test_skip_respects_cooldown(cur):
    recent_skip = _job(cur, "__skip_recent", posted_days_ago=1)
    old_skip = _job(cur, "__skip_old", posted_days_ago=1)
    pid = _pid(cur)
    cur.execute("INSERT INTO feedback (job_id, profile_id, was_skipped, rated_at) VALUES (%s, %s, TRUE, now())", (recent_skip, pid))
    cur.execute("INSERT INTO feedback (job_id, profile_id, was_skipped, rated_at) VALUES (%s, %s, TRUE, now() - interval '30 days')", (old_skip, pid))
    ids = _candidates(cur)
    assert recent_skip not in ids   # ancora in cooldown
    assert old_skip in ids          # cooldown scaduto: ricompare


def test_rated_job_is_never_a_candidate_again(cur):
    jid = _job(cur, "__rated", posted_days_ago=1)
    cur.execute("INSERT INTO feedback (job_id, profile_id, rating, rated_at) VALUES (%s, %s, 4, now() - interval '60 days')", (jid, _pid(cur)))
    assert jid not in _candidates(cur)


def test_filter_stays_fast_on_20k_jobs(cur):
    """Verifica che il filtro non rallenti il digest: 20.000 annunci in meno di 1 s."""
    cur.execute(
        """
        INSERT INTO jobs (source, external_id, title, date_posted, scraped_at, last_seen_at, embedding)
        SELECT 'test', '__perf_' || g, 'perf', current_date - (g %% 60),
               now() - ((g %% 40) || ' days')::interval, now() - ((g %% 15) || ' days')::interval,
               %s::vector
        FROM generate_series(1, 20000) g
        """,
        (VECTOR,),
    )
    cur.execute(
        "INSERT INTO profile_jobs (profile_id, job_id, found_at, last_seen_at) "
        "SELECT %s, id, now(), now() FROM jobs WHERE external_id LIKE '__perf_%%'",
        (_pid(cur),),
    )
    start = time.perf_counter()
    ids = _candidates(cur)
    elapsed = time.perf_counter() - start
    print(f"\ncandidate_job_ids su 20k annunci: {elapsed * 1000:.0f} ms, {len(ids)} candidati")
    assert elapsed < 1.0
