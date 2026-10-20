"""
Lo scraper aggiorna last_seen_at ogni volta che riscontra un annuncio già noto.
Usa il database reale con id di prova (prefisso __seen_test_) e li cancella sempre a fine test.
"""
import pandas as pd
import pytest


@pytest.fixture
def conn():
    try:
        from db.connection import get_connection
        c = get_connection()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database non raggiungibile: {exc}")
    try:
        yield c
    finally:
        with c.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE external_id LIKE '__seen_test_%'")
        c.commit()
        c.close()


def test_known_job_gets_last_seen_refreshed_and_is_not_counted_as_new(conn):
    from ingestion.scraper import _upsert_jobs

    with conn.cursor() as cur:
        cur.execute("SELECT MIN(id) FROM user_profile")
        pid = cur.fetchone()[0]

    df = pd.DataFrame([{"id": "__seen_test_1", "title": "Data Engineer", "site": "linkedin"}])

    assert _upsert_jobs(conn, df, pid) == 1          # primo giro: annuncio nuovo

    with conn.cursor() as cur:                  # simula un annuncio visto 10 giorni fa
        cur.execute("UPDATE jobs SET last_seen_at = now() - interval '10 days' "
                    "WHERE external_id = '__seen_test_1'")
    conn.commit()

    assert _upsert_jobs(conn, df, pid) == 0          # secondo giro: già noto, non è "nuovo"

    with conn.cursor() as cur:
        cur.execute("SELECT now() - last_seen_at < interval '1 minute' FROM jobs "
                    "WHERE external_id = '__seen_test_1'")
        assert cur.fetchone()[0] is True
