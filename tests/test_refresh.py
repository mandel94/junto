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


def test_running_state_with_fresh_heartbeat_blocks_a_second_start(state_dir, monkeypatch):
    refresh._write(901, running=True, stage="in corso")
    launched = []
    monkeypatch.setattr(refresh.subprocess, "Popen", lambda *a, **k: launched.append(a))
    assert refresh.start_refresh(901) is False
    assert launched == []


def test_start_launches_one_worker_process(state_dir, monkeypatch):
    launched = []
    monkeypatch.setattr(refresh.subprocess, "Popen", lambda *a, **k: launched.append(a))
    assert refresh.start_refresh(902) is True
    assert refresh.is_running(902) is True
    assert len(launched) == 1
    assert "ingestion.refresh_worker" in launched[0][0]
    assert "902" in launched[0][0]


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
    ok = refresh.run_refresh(904, "profilo di test", {"skills": "Python"}, {})
    state = refresh.get_state(904)
    assert ok is False
    assert state["running"] is False
    assert "scraping giù" in state["error"]


def test_should_refresh_respects_running_and_limit(state_dir, monkeypatch):
    now = datetime(2026, 10, 20, 12)
    cfg = {"scraping": {"min_refresh_interval_hours": 6}}

    monkeypatch.setattr(refresh, "get_last_refreshed", lambda pid: now - timedelta(hours=1))
    assert refresh.should_refresh(905, cfg=cfg, now=now) is False

    monkeypatch.setattr(refresh, "get_last_refreshed", lambda pid: None)
    assert refresh.should_refresh(905, cfg=cfg, now=now) is True
