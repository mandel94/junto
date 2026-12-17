"""Test unitari per aggiornamento automatico e manuale di profile_text."""
from unittest.mock import MagicMock

import numpy as np

from db import profiles
from ranking import rocchio


def _mock_db_for_count(count: int):
    cur = MagicMock()
    cur.fetchone.return_value = (count,)
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    return conn


def test_profile_text_refresh_only_on_threshold(monkeypatch):
    spawned = []

    class FakeThread:
        def __init__(self, target, daemon):
            spawned.append(target)

        def start(self):
            pass

    monkeypatch.setattr(rocchio, "load_settings", lambda: {"digest": {"profile_text_refresh_every_n_votes": 10}})
    monkeypatch.setattr(rocchio.threading, "Thread", FakeThread)
    rocchio._PENDING_TEXT_REFRESH.clear()

    # Sotto soglia o aggiornamento voto esistente: nessun thread
    for count in (0, 1, 5, 9, 11):
        monkeypatch.setattr(rocchio, "get_connection", lambda c=count: _mock_db_for_count(c))
        assert rocchio.maybe_refresh_profile_text_in_background(1, is_new_rating=True) is False

    monkeypatch.setattr(rocchio, "get_connection", lambda: _mock_db_for_count(10))
    assert rocchio.maybe_refresh_profile_text_in_background(1, is_new_rating=False) is False
    assert len(spawned) == 0

    # Al 10o voto nuovo: parte in background
    assert rocchio.maybe_refresh_profile_text_in_background(1, is_new_rating=True) is True
    assert len(spawned) == 1
    # Deduplica se gia' in corso per lo stesso profilo
    assert rocchio.maybe_refresh_profile_text_in_background(1, is_new_rating=True) is False
    rocchio._PENDING_TEXT_REFRESH.clear()


def test_refresh_profile_text_ollama_failure_is_silent_and_safe(monkeypatch):
    cur = MagicMock()
    cur.fetchone.return_value = ({"current_role": "Data Analyst"}, "Sintesi precedente")
    cur.fetchall.side_effect = [
        [("Data Scientist", "Acme", "Ottimo stack")],
        [("Sales", "Beta", "Fuori target")],
    ]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    monkeypatch.setattr(rocchio, "get_connection", lambda: conn)
    saved = []
    monkeypatch.setattr(rocchio, "update_profile_text", lambda pid, txt: saved.append((pid, txt)))

    class FailingClient:
        def chat(self, **kwargs):
            raise TimeoutError("Ollama non raggiungibile")

    monkeypatch.setattr(rocchio, "get_ollama_client", lambda: FailingClient())
    monkeypatch.setattr(rocchio, "get_ollama_model", lambda: "qwen2.5")

    ok = rocchio.refresh_profile_text(42)
    assert ok is False
    assert saved == []


def test_refresh_profile_text_success_strips_em_dash_and_saves(monkeypatch):
    cur = MagicMock()
    cur.fetchone.return_value = ({"current_role": "Python Developer"}, "Vecchia sintesi")
    cur.fetchall.side_effect = [
        [("Backend Python", "TechCo", "Remoto e SQL")],
        [("Frontend", "Agency", None)],
    ]
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur

    monkeypatch.setattr(rocchio, "get_connection", lambda: conn)
    saved = []
    monkeypatch.setattr(rocchio, "update_profile_text", lambda pid, txt: saved.append((pid, txt)))

    class OkClient:
        def __init__(self):
            self.prompts = []

        def chat(self, **kwargs):
            self.prompts.append(kwargs["messages"][0]["content"])
            return {"message": {"content": "Cerchi ruoli Python \u2014 preferisci backend."}}

    client = OkClient()
    monkeypatch.setattr(rocchio, "get_ollama_client", lambda: client)
    monkeypatch.setattr(rocchio, "get_ollama_model", lambda: "qwen2.5")

    ok = rocchio.refresh_profile_text(7)
    assert ok is True
    assert len(saved) == 1
    assert saved[0][0] == 7
    assert "\u2014" not in saved[0][1]
    assert "Cerchi ruoli Python - preferisci backend." == saved[0][1]
    # Verifica che i motivi espliciti (Mi piace perche' / Non mi piace perche') entrino nel prompt
    assert "Remoto e SQL" in client.prompts[0]
    assert "mi_piace_perche" in client.prompts[0]
    assert "non_mi_piace_perche" in client.prompts[0]
    # Verifica che le query includano motivi espliciti indipendentemente dal voto
    executed_sql = " ".join(c[0][0] for c in cur.execute.call_args_list)
    assert "NULLIF(btrim(f.like_reason), '') IS NOT NULL" in executed_sql
    assert "NULLIF(btrim(f.dislike_reason), '') IS NOT NULL" in executed_sql


def test_manual_update_answers_still_works(monkeypatch):
    cur = MagicMock()
    conn = MagicMock()
    conn.cursor.return_value.__enter__.return_value = cur
    monkeypatch.setattr(profiles, "get_connection", lambda: conn)

    emb = np.array([0.5, 0.5])
    profiles.update_answers(3, {"current_role": "ML Engineer"}, "Nuova sintesi manuale", emb)

    assert cur.execute.called
    sql, params = cur.execute.call_args[0]
    assert "UPDATE user_profile SET onboarding_answers" in sql
    assert params[1] == "Nuova sintesi manuale"
    assert params[2] == [0.5, 0.5]
    assert params[3] == 3
    assert conn.commit.called
