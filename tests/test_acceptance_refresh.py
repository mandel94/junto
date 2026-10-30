"""
Test di accettazione: "la ricerca di annunci funziona".

A differenza dei test unitari, questi girano il percorso vero: query → scraping → file
raw → DB → embedding → stato di preparazione. Usano il database reale con un profilo di
prova e annunci con id che iniziano per `__acc_` (cancellati sempre a fine test).

Si sostituisce solo ciò che chiama il servizio esterno: jobspy (siti di annunci), Ollama
(generazione query) e la configurazione di scraping. Il resto è codice dell'app.

Se questi test passano, la ricerca parte, salva i risultati e li porta nel digest.
"""
import uuid
from datetime import date

import pandas as pd
import pytest

from ingestion import refresh


PREFIX = f"__acc_{uuid.uuid4().hex[:8]}_"


def _fake_jobs(query_tag: str, n: int) -> pd.DataFrame:
    """Annunci con le stesse colonne che restituisce jobspy (vedi i log in data/refresh)."""
    rows = []
    for i in range(n):
        rows.append({
            "id": f"{PREFIX}{query_tag}_{i}",
            "site": "linkedin",
            "job_url": f"https://www.linkedin.com/jobs/view/{query_tag}{i}",
            "job_url_direct": None,
            "title": f"Data Scientist {query_tag} {i}",
            "company": "Azienda di prova",
            "location": "Milano, Lombardia, Italia",
            "date_posted": date.today(),
            "job_type": "fulltime",
            "is_remote": False,
            "min_amount": 40000.0,
            "max_amount": 55000.0,
            "currency": "EUR",
            "interval": "yearly",
            "salary_source": "direct_data",
            "description": f"Ruolo di prova {query_tag} {i}: Python, SQL e machine learning.",
        })
    return pd.DataFrame(rows)


@pytest.fixture(scope="module")
def profile_id():
    """Profilo di prova nel DB reale, cancellato a fine modulo (cancella anche voti e sessioni)."""
    try:
        from db.connection import get_connection
        from db.profiles import create_profile, delete_profile
        from ingestion.embedder import embed_single
        conn = get_connection()
        conn.close()
    except Exception as exc:  # noqa: BLE001
        pytest.skip(f"database o modello non disponibili: {exc}")

    pid = create_profile(
        name="__acc_test_profile",
        answers={"skills": "Python, SQL", "location": "Milano", "work_mode": "ibrido"},
        profile_text="Data scientist con esperienza in Python, SQL e machine learning.",
        embedding=embed_single("Data scientist con esperienza in Python, SQL e machine learning."),
    )
    yield pid
    _delete_test_jobs()
    delete_profile(pid)


def _delete_test_jobs() -> None:
    from db.connection import get_connection
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM jobs WHERE external_id LIKE %s", (f"{PREFIX}%",))
        conn.commit()
    finally:
        conn.close()


@pytest.fixture
def isolated(tmp_path, monkeypatch):
    """Stato e raw in cartelle temporanee, scraping configurato in modo esplicito."""
    from ingestion import scraper

    monkeypatch.setattr(refresh, "STATE_DIR", tmp_path / "refresh")
    monkeypatch.setattr(scraper, "_RAW_DIR", tmp_path / "raw")
    monkeypatch.setattr(scraper, "_load_scraping_config",
                        lambda: {"dry_run": False, "save_raw_dataframes": True})
    yield tmp_path
    _delete_test_jobs()


def _cfg() -> dict:
    return {
        "scraping": {"results_per_query": 5, "hours_old": 48, "sites": ["linkedin"]},
        "enrichment": {"heuristic_enabled": False, "llm_enabled": False},
    }


def test_raw_results_can_be_written_to_parquet(isolated):
    """Il file raw dei risultati viene scritto davvero, anche dopo aver caricato il modello."""
    from ingestion import scraper
    from ingestion.embedder import _get_model

    _get_model()  # il motore carica il modello prima di scrivere: l'ordine conta
    scraper._save_dataframe(_fake_jobs("raw", 2), 1, "test raw")

    files = list((isolated / "raw").glob("*.parquet"))
    assert len(files) == 1
    assert len(pd.read_parquet(files[0])) == 2


def test_failing_raw_dump_does_not_stop_the_search(isolated, monkeypatch, profile_id):
    """Il file raw è solo per il debug: se non si scrive, la ricerca va avanti lo stesso."""
    from ingestion import scraper

    monkeypatch.setattr(scraper, "scrape_jobs", lambda **kw: _fake_jobs("noraw", 3))
    monkeypatch.setattr(scraper, "_save_dataframe",
                        lambda *a, **kw: (_ for _ in ()).throw(ImportError("pyarrow mancante")))

    new_jobs = scraper.scrape_and_store(
        ["data scientist test"], results_per_query=5, profile_id=profile_id, sites=["linkedin"],
    )

    assert new_jobs == 3


def test_refresh_finds_jobs_and_reports_done(isolated, monkeypatch, profile_id):
    """Una ricerca completa: query → annunci nel DB collegati al profilo → stato 'Pronto'."""
    from db.connection import get_connection
    from ingestion import scraper
    from ingestion import query_generator

    monkeypatch.setattr(query_generator, "generate_queries",
                        lambda text, answers: ["data scientist ai europe", "machine learning milano"])
    monkeypatch.setattr(scraper, "scrape_jobs",
                        lambda **kw: _fake_jobs(kw["search_term"].replace(" ", "")[:6], 2))

    status = refresh.run_refresh(
        profile_id, "Data scientist", {"skills": "Python"}, _cfg(), scrape=True,
    )

    state = refresh._read(profile_id)
    assert status == refresh.DONE
    assert state["running"] is False
    assert state["error"] is None
    assert state["stage"] == "Pronto"
    assert state["new_jobs"] == 4

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM profile_jobs pj JOIN jobs j ON j.id = pj.job_id "
                "WHERE pj.profile_id = %s AND j.external_id LIKE %s",
                (profile_id, f"{PREFIX}%"),
            )
            assert cur.fetchone()[0] == 4
    finally:
        conn.close()
