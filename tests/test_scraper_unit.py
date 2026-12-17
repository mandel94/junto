"""Test unitari offline per ingestion/scraper.py."""
from unittest.mock import MagicMock

import pandas as pd

from ingestion import scraper


def _mock_conn(existing_ids=None, profile_count=0):
    conn = MagicMock()
    cur = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    existing = [(eid,) for eid in (existing_ids or [])]
    cur.fetchall.return_value = existing
    cur.fetchone.return_value = (profile_count,)
    return conn, cur


def test_fetch_new_linkedin_descriptions_skips_existing(monkeypatch):
    df = pd.DataFrame([
        {"id": "li-111", "site": "linkedin", "description": None},
        {"id": "li-222", "site": "linkedin", "description": ""},
        {"id": "in-333", "site": "indeed", "description": ""},
    ])
    conn, _ = _mock_conn(existing_ids=["li-111"])

    fetched = []

    class FakeLinkedIn:
        def _get_job_details(self, raw_id):
            fetched.append(raw_id)
            return {"description": f"Descrizione per {raw_id}"}

    import jobspy.linkedin as li_mod
    monkeypatch.setattr(li_mod, "LinkedIn", FakeLinkedIn)

    scraper._fetch_new_linkedin_descriptions(conn, df)

    assert fetched == ["222"]
    assert pd.isna(df.loc[0, "description"])
    assert df.loc[1, "description"] == "Descrizione per 222"


def test_scrape_and_store_adaptive_cap_and_skip_empty_sites(monkeypatch):
    conn, cur = _mock_conn(profile_count=65)
    monkeypatch.setattr(scraper, "get_connection", lambda: conn)
    monkeypatch.setattr(scraper, "_load_scraping_config",
                        lambda: {"dry_run": False, "save_raw_dataframes": False})
    monkeypatch.setattr(scraper, "_fetch_new_linkedin_descriptions", lambda c, d: None)
    monkeypatch.setattr(scraper, "_upsert_jobs", lambda c, d, pid: 0)
    monkeypatch.setattr(scraper, "_embed_new_jobs", lambda c: None)

    calls = []

    def fake_scrape_jobs(**kwargs):
        calls.append(kwargs)
        # Solo linkedin restituisce risultati; indeed resta sempre a 0
        return pd.DataFrame([{"id": f"li-{len(calls)}", "site": "linkedin", "title": "Dev"}])

    monkeypatch.setattr(scraper, "scrape_jobs", fake_scrape_jobs)
    # Forza esecuzione deterministica con 1 worker equivalente per verificare il conteggio streak
    queries = ["q1", "q2", "q3", "q4", "q5"]
    scraper.scrape_and_store(
        queries,
        results_per_query=50,
        sites=["linkedin", "indeed"],
        profile_id=1,
    )

    assert len(calls) == 5
    # Cap adattivo a 30 per profili >= 50 annunci e linkedin_fetch_description=False
    assert all(c["results_wanted"] == 30 for c in calls)
    assert all(c["linkedin_fetch_description"] is False for c in calls)
    # Dopo 2 query senza risultati su indeed, almeno le query successive lo saltano
    assert any("indeed" not in c["site_name"] for c in calls[2:])
