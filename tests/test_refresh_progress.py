"""Barra di avanzamento della ricerca: stima del tempo e stato senza chiavi opzionali."""
import ingestion.refresh as refresh


def test_no_estimate_before_enough_progress():
    state = {"started_ts": 1000.0, "progress": 0.03}
    elapsed, remaining = refresh.estimate(state, 1030.0)
    assert elapsed == 30.0 and remaining is None


def test_no_estimate_in_the_first_seconds():
    _, remaining = refresh.estimate({"started_ts": 1000.0, "progress": 0.5}, 1005.0)
    assert remaining is None


def test_estimate_extrapolates_from_progress():
    elapsed, remaining = refresh.estimate({"started_ts": 1000.0, "progress": 0.25}, 1060.0)
    assert elapsed == 60.0
    assert round(remaining) == 180


def test_state_without_start_has_no_estimate():
    assert refresh.estimate({"queued": True}, 1000.0) == (0.0, None)


def test_old_engine_state_falls_back_to_started_at():
    """Lo stato scritto da un motore senza started_ts ha solo started_at (ora del DB, UTC)."""
    from datetime import datetime, timezone
    started = datetime(2026, 11, 8, 19, 0, 0)
    now_ts = datetime(2026, 11, 8, 19, 2, 0, tzinfo=timezone.utc).timestamp()
    elapsed, remaining = refresh.estimate({"running": True, "started_at": started}, now_ts)
    assert elapsed == 120.0
    assert remaining is None  # nessun avanzamento noto: niente stima inventata


def test_queued_state_has_no_running_key(tmp_path, monkeypatch):
    """Uno stato 'in coda' non ha 'running': la UI deve leggerlo con .get (era un KeyError)."""
    monkeypatch.setattr(refresh, "STATE_DIR", tmp_path)
    refresh._write(910, queued=True, stage="In coda (posizione 1)")
    state = refresh.get_state(910)
    assert "running" not in state
    assert state.get("running") is None


def test_progress_text_omits_remaining_time(monkeypatch):
    """La barra UI mostra fase e tempo trascorso ma non il tempo rimanente."""
    from ui.pages import digest

    monkeypatch.setattr(digest.time, "time", lambda: 1060.0)
    fraction, text = digest._progress_text({
        "phase": "search",
        "started_ts": 1000.0,
        "progress": 0.25,
    })
    assert fraction == 0.25
    assert "Cerco nuovi annunci" in text
    assert "1 min 00 s trascorsi" in text
    assert "rimanent" not in text.lower()
