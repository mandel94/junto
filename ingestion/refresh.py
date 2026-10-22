"""
Stato e lavoro di preparazione per profilo.

- Lo stato sta in un file JSON per profilo (data/refresh/profile_<id>.json), scritto in
  modo atomico. L'interfaccia lo legge a intervalli brevi.
- Chi esegue il lavoro è il motore di preparazione (ingestion/prep_engine.py), in un
  processo separato: un crash delle librerie native non abbatte l'interfaccia.
- Limite di frequenza per profilo: un profilo aggiornato da meno di
  `scraping.min_refresh_interval_hours` non viene riscansionato.
- Streaming: lo scraper embedda dopo ogni query, quindi i nuovi annunci compaiono nel
  digest mentre la ricerca continua.
"""
import json
import logging
import os
from datetime import datetime, timedelta
from pathlib import Path

from app_config import load_settings
from db.profiles import db_now, get_last_refreshed, mark_refreshed

logger = logging.getLogger(__name__)

ROOT = Path(__file__).resolve().parent.parent
STATE_DIR = ROOT / "data" / "refresh"
# Se il motore non scrive il battito per questo tempo, si considera interrotto.
STALE_AFTER = timedelta(minutes=10)

DONE, PREEMPTED, FAILED = "done", "preempted", "failed"


def _state_path(profile_id: int) -> Path:
    return STATE_DIR / f"profile_{profile_id}.json"


def _read(profile_id: int) -> dict | None:
    path = _state_path(profile_id)
    if not path.exists():
        return None
    try:
        with open(path, encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        return None
    for key in ("started_at", "finished_at", "heartbeat"):
        if raw.get(key):
            raw[key] = datetime.fromisoformat(raw[key])
    return raw


def _write(profile_id: int, **fields) -> None:
    """Aggiorna lo stato del profilo in modo atomico (file temporaneo + rename)."""
    STATE_DIR.mkdir(parents=True, exist_ok=True)
    state = _read(profile_id) or {}
    state.update(fields)
    state["heartbeat"] = datetime.now()
    serializable = {
        k: (v.isoformat() if isinstance(v, datetime) else v) for k, v in state.items()
    }
    tmp = _state_path(profile_id).with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(serializable, f, ensure_ascii=False)
    os.replace(tmp, _state_path(profile_id))


def get_state(profile_id: int, now: datetime | None = None) -> dict | None:
    """Stato della preparazione del profilo, o None. Un 'in corso' senza battito recente diventa interrotto."""
    state = _read(profile_id)
    if state is None:
        return None
    now = now or datetime.now()
    if state.get("running") and state.get("heartbeat") and now - state["heartbeat"] > STALE_AFTER:
        state.update(running=False, error="il motore si è interrotto (nessun aggiornamento recente)",
                     stage="Aggiornamento non riuscito")
    return state


def is_running(profile_id: int, now: datetime | None = None) -> bool:
    state = get_state(profile_id, now)
    return bool(state and state.get("running"))


def is_stale(last_refreshed_at: datetime | None, now: datetime, min_hours: float) -> bool:
    """True se il profilo va riscansionato (mai aggiornato, o aggiornato troppo tempo fa)."""
    if last_refreshed_at is None:
        return True
    return now - last_refreshed_at >= timedelta(hours=min_hours)


def should_refresh(profile_id: int, cfg: dict | None = None, now: datetime | None = None) -> bool:
    """Vero se il profilo non è in corso e il limite di frequenza è scaduto (tempo del DB)."""
    now = now or db_now()
    if is_running(profile_id, now):
        return False
    cfg = cfg or load_settings()
    min_hours = float(cfg.get("scraping", {}).get("min_refresh_interval_hours", 6))
    return is_stale(get_last_refreshed(profile_id), now, min_hours)


def run_refresh(profile_id: int, profile_text: str, answers: dict, cfg: dict, *,
                scrape: bool = True, should_stop=None) -> str:
    """
    Lavoro di preparazione di un profilo. Chiamato dal motore.

    - scrape=True: cerca nuovi annunci (query, scraping, tag, embedding).
    - should_stop(): se True, si ferma al prossimo punto sicuro e restituisce PREEMPTED
      (il profilo non risulta aggiornato, così il motore lo riprende più tardi).
    Restituisce DONE, PREEMPTED o FAILED.
    """
    from enrichment.extractor import enrich_top_pool
    from enrichment.heuristic import tag_unprocessed_jobs
    from ingestion.query_generator import generate_queries
    from ingestion.scraper import scrape_and_store

    scraping = cfg.get("scraping", {})
    enrichment = cfg.get("enrichment", {})
    stop = should_stop or (lambda: False)

    def progress(msg: str) -> None:
        _write(profile_id, stage=msg)

    def preempted() -> str:
        _write(profile_id, running=False, stage="In pausa: un altro profilo ha la priorità",
               finished_at=datetime.now())
        logger.info("Profile %d preempted", profile_id)
        return PREEMPTED

    _write(profile_id, running=True, queued=False, new_jobs=0, error=None,
           stage="Cerco nuovi annunci…" if scrape else "Preparo i punti chiave…",
           started_at=db_now(), finished_at=None)
    try:
        new_jobs = 0
        if scrape:
            progress("Genero le query dal tuo profilo…")
            queries = generate_queries(profile_text, answers)
            new_jobs = scrape_and_store(
                queries,
                results_per_query=scraping.get("results_per_query", 50),
                hours_old=scraping.get("hours_old", 720),
                sites=scraping.get("sources", ["linkedin", "indeed", "glassdoor"]),
                progress_cb=lambda msg: (progress(msg), _write(profile_id, new_jobs=_count_new(profile_id))),
                profile_id=profile_id,
                should_stop=stop,
            )
            _write(profile_id, new_jobs=new_jobs)
            if stop():
                return preempted()

            if enrichment.get("heuristic_enabled", True):
                progress("Analizzo le offerte (seniority, skill, area)…")
                skills = answers.get("skills", "")
                skill_list = ([s.strip() for s in skills.split(",") if s.strip()]
                              if isinstance(skills, str) else list(skills or []))
                tag_unprocessed_jobs(skill_list)

            mark_refreshed(profile_id)

        if enrichment.get("llm_enabled", True):
            progress("Preparo i punti chiave dei primi annunci…")
            enrich_top_pool(profile_id, enrichment.get("max_llm_jobs", 40),
                            progress_cb=lambda done, total: _write(profile_id, stage=f"Punti chiave {done}/{total}"),
                            should_stop=stop)
            if stop():
                return preempted()

        _write(profile_id, running=False, stage="Pronto", finished_at=datetime.now())
        logger.info("Profile %d prepared: %d new jobs", profile_id, new_jobs)
        return DONE
    except Exception as exc:  # noqa: BLE001 - lo stato di errore deve arrivare alla UI
        logger.error("Profile %d preparation failed", profile_id, exc_info=True)
        _write(profile_id, running=False, error=str(exc), stage="Aggiornamento non riuscito",
               finished_at=datetime.now())
        return FAILED


def _count_new(profile_id: int) -> int:
    """Annunci che questo profilo ha trovato per la prima volta in questo refresh."""
    from db.connection import get_connection
    state = _read(profile_id) or {}
    started = state.get("started_at")
    if started is None:
        return 0
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM profile_jobs WHERE profile_id = %s AND found_at >= %s",
                        (profile_id, started))
            return int(cur.fetchone()[0])
    finally:
        conn.close()
