"""Motore di preparazione: coda, priorità, un solo motore alla volta, prelazione. Niente DB né scraping reali."""
import os
import time

import pytest

from ingestion import prep_engine, refresh


class _FakeProcess:
    """Processo finto: il pid è quello di questo test, quindi risulta vivo."""
    pid = os.getpid()


@pytest.fixture
def engine(tmp_path, monkeypatch):
    """Cartella di stato isolata e processo del motore finto (conta gli avvii)."""
    monkeypatch.setattr(refresh, "STATE_DIR", tmp_path)
    launched = []

    def fake_popen(*args, **kwargs):
        launched.append(args)
        return _FakeProcess()

    monkeypatch.setattr(prep_engine.subprocess, "Popen", fake_popen)
    return launched


def test_requests_keep_order_and_priority_goes_first(engine):
    prep_engine.request([1, 2, 3])
    prep_engine.request([3], priority=3)
    assert prep_engine._read_queue()["queue"] == [3, 1, 2]
    assert prep_engine._read_queue()["priority"] == 3


def test_queued_profiles_are_marked_in_their_state(engine):
    prep_engine.request([1, 2])
    state = refresh.get_state(2)
    assert state["queued"] is True
    assert "posizione 2" in state["stage"]


def test_only_one_engine_is_started_at_a_time(engine):
    prep_engine.request([1])
    prep_engine.request([2])
    assert len(engine) == 1


def test_profile_being_worked_on_is_not_queued_again(engine):
    assert prep_engine._take_lock() is True          # motore attivo, sta lavorando su 2
    prep_engine._write_queue({"queue": [], "priority": None, "current": 2})
    prep_engine.request([2])
    assert prep_engine._read_queue()["queue"] == []


def test_stale_current_from_a_dead_engine_does_not_block_queueing(engine):
    """Il motore è morto a metà su un profilo: quel profilo deve poter essere riaccodato."""
    prep_engine._write_queue({"queue": [], "priority": None, "current": 3})
    prep_engine.request([3])
    assert prep_engine._read_queue()["queue"] == [3]


def test_no_engine_is_started_for_an_empty_queue(engine):
    prep_engine.request([])
    assert engine == []


def test_orphan_lock_is_replaced(engine, tmp_path):
    lock = prep_engine._lock_path()
    lock.write_text("", encoding="utf-8")
    old = time.time() - 3600
    os.utime(lock, (old, old))
    assert prep_engine.engine_alive() is False
    assert prep_engine._take_lock() is True


def test_fresh_lock_blocks_a_second_engine(engine):
    assert prep_engine._take_lock() is True
    assert prep_engine._take_lock() is False


def test_lock_of_a_dead_engine_is_replaced_at_once(engine):
    """Un motore morto di colpo (crash nativo) non deve bloccare le richieste per 10 minuti."""
    lock = prep_engine._lock_path()
    lock.write_text("999999", encoding="utf-8")   # pid che non esiste
    assert prep_engine.engine_alive() is False
    assert prep_engine._take_lock() is True


def test_engine_releases_only_its_own_lock(engine):
    lock = prep_engine._lock_path()
    lock.write_text("999999", encoding="utf-8")   # lock di un altro motore
    prep_engine._release_lock()
    assert lock.exists()


def test_running_profile_yields_only_to_a_priority_profile(engine):
    prep_engine._write_queue({"queue": [], "priority": 5, "current": 2})
    assert prep_engine._should_yield(2) is True
    assert prep_engine._should_yield(5) is False


def test_no_priority_means_no_interruption(engine):
    prep_engine._write_queue({"queue": [7], "priority": None, "current": 2})
    assert prep_engine._should_yield(2) is False


def test_pop_clears_priority_and_marks_current(engine):
    prep_engine._write_queue({"queue": [5, 7], "priority": 5, "current": None})
    assert prep_engine._pop_next() == 5
    q = prep_engine._read_queue()
    assert q == {"queue": [7], "priority": None, "current": 5}


def test_pop_on_empty_queue_returns_none(engine):
    prep_engine._write_queue({"queue": [], "priority": None, "current": None})
    assert prep_engine._pop_next() is None


def test_preempted_profile_resumes_right_after_the_priority_one(engine):
    prep_engine._write_queue({"queue": [5, 7], "priority": 5, "current": 2})
    prep_engine._requeue_preempted(2)
    assert prep_engine._read_queue()["queue"] == [5, 2, 7]
    assert refresh.get_state(2)["queued"] is True


def test_queueing_stale_running_profile_clears_old_timer(engine):
    """Un crash precedente lascia running=True e started_ts vecchio: accodarlo deve azzerarli."""
    import json
    from datetime import datetime, timedelta, timezone

    refresh._write(
        3,
        running=True,
        started_ts=time.time() - 6000 * 60,
        phase="keypoints",
        progress=0.25,
        stage="Preparo i punti chiave",
    )
    path = refresh._state_path(3)
    data = json.loads(path.read_text(encoding="utf-8"))
    data["heartbeat"] = (datetime.now(timezone.utc) - timedelta(hours=2)).isoformat()
    path.write_text(json.dumps(data), encoding="utf-8")

    prep_engine.request([3])
    state = refresh.get_state(3)
    assert state["running"] is False
    assert state["queued"] is True
    assert state["started_ts"] is None
    assert state["started_at"] is None
    assert refresh.estimate(state, time.time()) == (0.0, None)
