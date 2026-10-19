"""Registro dell'arricchimento in background: niente duplicati, stato pulito."""
import threading
import time

import enrichment.background as bg


def _fake_enrich(release: threading.Event, calls: list):
    def _enrich(job_ids):
        calls.append(list(job_ids))
        release.wait(timeout=5)
        return {}
    return _enrich


def _wait_until(predicate, timeout=5.0):
    end = time.time() + timeout
    while time.time() < end:
        if predicate():
            return True
        time.sleep(0.01)
    return False


def test_same_job_is_not_enriched_twice_while_pending(monkeypatch):
    release = threading.Event()
    calls: list = []
    monkeypatch.setattr(bg, "enrich_jobs", _fake_enrich(release, calls))

    assert bg.enrich_in_background([7]) == [7]
    assert bg.enrich_in_background([7]) == []          # già in corso: nessun secondo avvio
    assert bg.is_pending(7)

    release.set()
    assert _wait_until(lambda: not bg.is_pending(7))
    assert calls == [[7]]


def test_pending_is_cleared_even_if_enrichment_fails(monkeypatch):
    def _boom(job_ids):
        raise RuntimeError("Ollama giù")

    monkeypatch.setattr(bg, "enrich_jobs", _boom)
    bg.enrich_in_background([9])
    assert _wait_until(lambda: not bg.is_pending(9))


def test_different_jobs_start_independently(monkeypatch):
    release = threading.Event()
    calls: list = []
    monkeypatch.setattr(bg, "enrich_jobs", _fake_enrich(release, calls))

    started = bg.enrich_in_background([1, 2, 3])
    assert started == [1, 2, 3]
    release.set()
    assert _wait_until(lambda: not any(bg.is_pending(i) for i in (1, 2, 3)))
