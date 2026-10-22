"""Refresh per profilo: scadenza, lock su file, battito, errori. Nessuno scraping reale."""
from datetime import datetime, timedelta

import pytest

import ingestion.refresh as refresh


@pytest.fixture
def state_dir(tmp_path, monkeypatch):
    monkeypatch.setattr(refresh, "STATE_DIR", tmp_path)
    return tmp_path


def test_never_refreshed_is_stale():
    assert refresh.is_stale(None, datetime(2026, 10, 20, 12), min_hours=6) is True


def test_recent_refresh_is_not_stale():
    now = datetime(2026, 10, 20, 12)
    assert refresh.is_stale(now - timedelta(hours=2), now, min_hours=6) is False


def test_refresh_older_than_limit_is_stale():
    now = datetime(2026, 10, 20, 12)
    assert refresh.is_stale(now - timedelta(hours=6), now, min_hours=6) is True


def test_stalled_worker_is_reported_as_interrupted(state_dir):
    long_ago = datetime.now() - timedelta(hours=1)
    refresh._write(903, running=True, stage="in corso")
    # simula un battito vecchio di un'ora
    import json
    path = refresh._state_path(903)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["heartbeat"] = long_ago.isoformat()
    path.write_text(json.dumps(data), encoding="utf-8")

    state = refresh.get_state(903)
    assert state["running"] is False
    assert "interrot" in state["error"]
    assert refresh.is_running(903) is False


def test_failure_is_written_to_state(state_dir, monkeypatch):
    import ingestion.query_generator as qg

    def _boom(*args, **kwargs):
        raise RuntimeError("scraping giù")

    monkeypatch.setattr(qg, "generate_queries", _boom)
    status = refresh.run_refresh(904, "profilo di test", {"skills": "Python"}, {})
    state = refresh.get_state(904)
    assert status == refresh.FAILED
    assert state["running"] is False
    assert "scraping giù" in state["error"]


def test_preempted_scrape_is_not_marked_refreshed(state_dir, monkeypatch):
    """Interrotto a metà: il profilo non risulta aggiornato, quindi verrà riscansionato."""
    import ingestion.query_generator as qg
    import ingestion.scraper as scraper

    marked = []
    monkeypatch.setattr(qg, "generate_queries", lambda *a, **k: ["data analyst"])
    monkeypatch.setattr(scraper, "scrape_and_store", lambda *a, **k: 0)
    monkeypatch.setattr(refresh, "mark_refreshed", lambda pid: marked.append(pid))

    status = refresh.run_refresh(906, "profilo", {}, {}, should_stop=lambda: True)
    assert status == refresh.PREEMPTED
    assert marked == []
    assert refresh.get_state(906)["running"] is False


def test_should_refresh_respects_running_and_limit(state_dir, monkeypatch):
    now = datetime(2026, 10, 20, 12)
    cfg = {"scraping": {"min_refresh_interval_hours": 6}}

    monkeypatch.setattr(refresh, "get_last_refreshed", lambda pid: now - timedelta(hours=1))
    assert refresh.should_refresh(905, cfg=cfg, now=now) is False

    monkeypatch.setattr(refresh, "get_last_refreshed", lambda pid: None)
    assert refresh.should_refresh(905, cfg=cfg, now=now) is True
