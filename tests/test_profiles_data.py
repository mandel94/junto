"""Regole sui dati per profilo (sola lettura sul DB reale; saltati se il DB non è raggiungibile)."""
import pytest


@pytest.fixture
def cur():
    try:
        from db.connection import get_connection
        conn = get_connection()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database non raggiungibile: {exc}")
    cursor = conn.cursor()
    yield cursor
    conn.close()


@pytest.mark.parametrize("table", ["feedback", "ranking_sessions", "model_checkpoints"])
def test_no_orphan_rows_without_profile(cur, table):
    cur.execute(f"SELECT COUNT(*) FROM {table} WHERE profile_id IS NULL")
    assert cur.fetchone()[0] == 0, f"{table}: righe senza profile_id"


def test_every_job_with_feedback_belongs_to_a_profile(cur):
    cur.execute(
        """
        SELECT COUNT(*) FROM feedback f
        WHERE NOT EXISTS (
            SELECT 1 FROM profile_jobs pj WHERE pj.profile_id = f.profile_id AND pj.job_id = f.job_id
        )
        """
    )
    assert cur.fetchone()[0] == 0
