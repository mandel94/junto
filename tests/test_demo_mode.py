"""
Test della Modalità Demo (`JUNTO_DEMO_MODE=1`):
- Integrità dello snapshot esportato e idratazione dinamica delle date a runtime;
- Isolamento completo tra sessioni demo indipendenti;
- Creazione profilo da Wizard + sintesi deterministica senza Ollama né PostgreSQL;
- Aggiornamento punteggi cosine similarity (Rocchio in numpy) al voto;
- Campionamento nuovi annunci ("Cerca nuovi annunci") nel rispetto dei filtri attivi.
"""
from __future__ import annotations

from datetime import datetime, timedelta
import random

import numpy as np
import pytest

import db.connection as db_conn
import db.profiles as profiles_mod
from demo.mode import is_demo_mode
from demo.store import DEMO_STORE_KEY, DemoStore, load_snapshot_raw
from demo.synthesizer import synthesize_profile_deterministic
import ingestion.prep_engine as prep_engine
import ollama_client
import onboarding.wizard as wizard_mod
from ranking.filters import matches_filters
from ranking.freshness import is_job_fresh
import ranking.rocchio as rocchio_mod
import ranking.scorer as scorer_mod
import ranking.selector as selector_mod


def _forbid(*_args, **_kwargs):
    raise AssertionError("Chiamata vietata in modalità demo (PostgreSQL/Ollama non devono essere usati)")


def test_is_demo_mode_flag(monkeypatch):
    monkeypatch.delenv("JUNTO_DEMO_MODE", raising=False)
    assert is_demo_mode() is False
    monkeypatch.setenv("JUNTO_DEMO_MODE", "0")
    assert is_demo_mode() is False
    monkeypatch.setenv("JUNTO_DEMO_MODE", "1")
    assert is_demo_mode() is True


def test_snapshot_integrity_and_dynamic_date_hydration():
    raw = load_snapshot_raw()
    jobs = raw["jobs"]
    meta = raw["metadata"]

    assert 120 <= len(jobs) <= 180
    assert meta["total_jobs"] == len(jobs)
    assert len(meta["sectors"]) >= 3
    assert len(raw["profiles"]) >= 2

    # Simula un avvio lontano nel futuro (anno 2031) per verificare che le date
    # relative non scadano mai rispetto a max_posting_age_days=30 e max_unseen_days=7.
    future_now = datetime(2031, 6, 15, 10, 0, 0)
    store = DemoStore(raw, now_utc=future_now)

    fresh_cfg = {"freshness": {"max_posting_age_days": 30, "max_unseen_days": 7}}
    for jid, job in store.jobs.items():
        assert job["date_posted"] <= future_now.date()
        assert (future_now.date() - job["date_posted"]).days <= 20
        assert (future_now - job["last_seen_at"]).days <= 3
        assert is_job_fresh(job, now_utc=future_now, cfg=fresh_cfg) is True
        assert job["enriched_keypoints"]
        assert "\u2014" not in job["title"]

    # Ogni profilo pre-popolato ha candidati freschi, salvati e storico subito pronti
    for prof in store.list_profile_records():
        pid = prof["id"]
        cands = store.candidate_job_ids(pid, cfg=fresh_cfg)
        assert len(cands) >= 10
        assert len(store.load_bookmarked(pid)) >= 2
        assert store.count_history(pid, None, "Tutte") >= 8
        assert "\u2014" not in prof["profile_text"]

    # Un annuncio artificialmente vecchio viene correttamente scartato da freshness.py
    old_job = dict(next(iter(store.jobs.values())))
    old_job["date_posted"] = future_now.date() - timedelta(days=45)
    assert is_job_fresh(old_job, now_utc=future_now, cfg=fresh_cfg) is False


def test_two_demo_sessions_are_completely_isolated():
    session_a = DemoStore.from_snapshot()
    session_b = DemoStore.from_snapshot()

    initial_profiles_b = [p["id"] for p in session_b.list_profile_records()]
    initial_ratings_b = session_b.count_ratings(1)

    # Sessione A: vota un annuncio, crea un profilo, elimina un profilo esistente
    cand_a = session_a.candidate_job_ids(1)[0]
    sid = session_a.get_or_create_session(1, "rocchio", 10)
    session_a.save_rating(cand_a, 5, sid, 1, like_reason="Perfetto")
    session_a.save_bookmark(cand_a, sid, 1)

    emb = np.ones(768, dtype=np.float64)
    emb /= np.linalg.norm(emb)
    new_pid = session_a.create_profile("Nuovo Utente A", {"current_role": "Backend Engineer"}, "Sintesi A", emb)
    session_a.delete_profile(2)

    assert session_a.count_ratings(1) == initial_ratings_b + 1
    assert session_a.get_profile_record(new_pid) is not None
    assert session_a.get_profile_record(2) is None

    # Sessione B resta 100% intatta
    assert [p["id"] for p in session_b.list_profile_records()] == initial_profiles_b
    assert session_b.count_ratings(1) == initial_ratings_b
    assert session_b.get_profile_record(new_pid) is None
    assert session_b.get_profile_record(2) is not None
    assert cand_a in session_b.candidate_job_ids(1)


def test_wizard_profile_creation_and_deterministic_synthesis_without_ollama_or_db(monkeypatch):
    monkeypatch.setenv("JUNTO_DEMO_MODE", "1")
    monkeypatch.setattr(db_conn, "get_connection", _forbid)
    monkeypatch.setattr(ollama_client, "get_ollama_client", _forbid)
    monkeypatch.setattr(wizard_mod, "get_ollama_client", _forbid)
    monkeypatch.setattr(rocchio_mod, "get_ollama_client", _forbid)

    store = DemoStore.from_snapshot()
    monkeypatch.setattr(profiles_mod, "get_demo_store", lambda: store)
    monkeypatch.setattr(scorer_mod, "get_demo_store", lambda: store)
    monkeypatch.setattr(selector_mod, "get_demo_store", lambda: store)
    monkeypatch.setattr(rocchio_mod, "get_demo_store", lambda: store)

    # Prep engine disattivato in demo mode
    assert prep_engine.engine_alive() is False
    prep_engine.start_on_boot()
    prep_engine.request([1], priority=1)

    answers = {
        "current_role": "Cloud Backend Developer",
        "experience_years": "2–5",
        "seniority_target": "mid",
        "industries": ["Tech / Software"],
        "skills": "Python, FastAPI, Docker, Kubernetes, PostgreSQL",
        "soft_skills": "autonomia, lavoro in team",
        "skills_to_learn": "Go, Terraform",
        "work_mode": "remoto",
        "geo_areas": ["italia"],
        "cities": "",
        "location": "Italia",
        "relocation": "no",
        "salary_min": 40000,
        "salary_max": 55000,
        "company_size": ["PMI"],
        "excluded_roles": "Sales",
        "excluded_sectors": ["Tobacco"],
    }

    text, by_llm = wizard_mod._synthesize_profile(answers)
    assert by_llm is False
    assert "Cloud Backend Developer" in text
    assert "Python" in text
    assert "remoto" in text
    assert "\u2014" not in text

    # Crea il profilo nel DemoStore usando un vettore unitario fittizio (evita il costo del modello in CI)
    emb = np.array(store.jobs[1]["embedding"], dtype=np.float64)
    new_id = profiles_mod.create_profile("Profilo Test Demo", answers, text, emb, filters={"geo_areas": ["italia"]})

    prof = profiles_mod.get_profile(new_id)
    assert prof is not None
    assert prof.name == "Profilo Test Demo"
    assert prof.model_phase == "rocchio"

    scores, phase = scorer_mod.get_scores_with_phase(new_id)
    assert phase == "rocchio"
    assert len(scores) >= 10
    digest_ids = selector_mod.build_digest(new_id, n=10, scores=scores, score_phase=phase)
    assert len(digest_ids) == 10

    # Verifica rigenerazione deterministica della sintesi dopo voti (senza Ollama)
    sid = store.get_or_create_session(new_id, "rocchio", 10)
    store.save_rating(digest_ids[0], 5, sid, new_id, like_reason="Stack cloud molto interessante")
    store.save_rating(digest_ids[1], 1, sid, new_id, dislike_reason="Troppo commerciale")

    monkeypatch.setattr(
        rocchio_mod,
        "load_settings",
        lambda: {"digest": {"profile_text_refresh_every_n_votes": 2}},
    )
    updated = rocchio_mod.maybe_refresh_profile_text_in_background(new_id, is_new_rating=True)
    assert updated is True
    refreshed_prof = profiles_mod.get_profile(new_id)
    assert refreshed_prof is not None
    assert "Stack cloud molto interessante" in refreshed_prof.profile_text
    assert "Troppo commerciale" in refreshed_prof.profile_text
    assert "\u2014" not in refreshed_prof.profile_text


def test_rocchio_updates_scores_after_rating_and_sample_new_jobs_respects_filters(monkeypatch):
    monkeypatch.setenv("JUNTO_DEMO_MODE", "1")
    store = DemoStore.from_snapshot()
    monkeypatch.setattr(scorer_mod, "get_demo_store", lambda: store)
    monkeypatch.setattr(rocchio_mod, "get_demo_store", lambda: store)

    pid = 1
    scores_before, phase = scorer_mod.get_scores_with_phase(pid)
    assert phase == "rocchio"
    cands = sorted(scores_before.items(), key=lambda x: x[1])
    low_job_id = cands[0][0]
    other_job_id = cands[-1][0]

    # Vota 5 un annuncio inizialmente meno affine: il vettore profilo si sposta e gli score cambiano
    sid = store.get_or_create_session(pid, "rocchio", 10)
    old_vec = store.profiles[pid]["profile_embedding"].copy()
    store.save_rating(low_job_id, 5, sid, pid)
    new_vec = rocchio_mod.update_profile_embedding(pid)

    assert not np.allclose(old_vec, new_vec)
    scores_after, _ = scorer_mod.get_scores_with_phase(pid)
    assert low_job_id not in scores_after
    assert scores_after[other_job_id] != pytest.approx(scores_before[other_job_id], abs=1e-7)

    # Campionamento nuovi annunci ("Cerca nuovi annunci")
    before_attached = set(store.profile_jobs[pid].keys())
    res1 = store.sample_new_jobs(pid, batch_size=15, rng=random.Random(7))
    after_attached = set(store.profile_jobs[pid].keys())

    assert res1["added"] == 15
    assert len(after_attached - before_attached) == 15
    assert before_attached.issubset(after_attached)

    # Applica un filtro restrittivo (solo remoto) e verifica che i nuovi campionati lo rispettino
    store.update_filters(pid, {"work_modes": ["remoto"]})
    before_remote = set(store.profile_jobs[pid].keys())
    res_rem = store.sample_new_jobs(pid, batch_size=10, rng=random.Random(7))
    added_remote_ids = set(store.profile_jobs[pid].keys()) - before_remote
    for jid in added_remote_ids:
        assert matches_filters(store.jobs[jid], {"work_modes": ["remoto"]}, today=store.today())

    # Esaurisce completamente il catalogo per quel filtro: added deve tornare 0
    while True:
        r = store.sample_new_jobs(pid, batch_size=50, rng=random.Random(7))
        if r["added"] == 0:
            break
    assert store.sample_new_jobs(pid, batch_size=10)["added"] == 0


def test_deterministic_synthesizer_handles_minimal_answers_without_em_dash():
    text = synthesize_profile_deterministic({"current_role": "Data Engineer"})
    assert "Data Engineer" in text
    assert "\u2014" not in text
