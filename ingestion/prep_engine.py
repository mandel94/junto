"""
Motore di preparazione: un solo processo prepara i profili attivi, uno alla volta.

Cosa fa per ogni profilo in coda:
1. se il profilo è scaduto (limite di frequenza), cerca nuovi annunci;
2. calcola i punti chiave dei primi annunci del digest.

Ordine: all'avvio del server vanno in coda i profili attivi, dal più usato di recente.
Quando apri un profilo, questo passa in testa (priorità). Se il motore sta lavorando su
un altro profilo, lo interrompe al prossimo punto sicuro (fra due query o fra due annunci)
e lo rimette in coda subito dopo. Il lavoro già fatto resta nel DB.

Il modello di embedding si carica una sola volta, qui, nel processo del motore.
Il server Streamlit non fa lavoro pesante: accoda, legge lo stato e lo mostra.

File in data/refresh/: queue.json (coda e priorità), engine.lock (motore attivo, rinnovato
a ogni passo), profile_<id>.json (stato di ogni profilo), engine.log.

Avvio del motore: python -m ingestion.prep_engine
"""
import json
import logging
import os
import subprocess
import sys
import time

from app_config import load_settings
from db.profiles import active_profiles, get_profile
from demo.mode import is_demo_mode
from ingestion import refresh
from ingestion.refresh import DONE, PREEMPTED, STALE_AFTER, run_refresh, should_refresh

logger = logging.getLogger(__name__)

_BOOTED = False


def _queue_path():
    return refresh.STATE_DIR / "queue.json"


def _lock_path():
    return refresh.STATE_DIR / "engine.lock"


# ─── coda ─────────────────────────────────────────────────────────────────────

def _read_queue() -> dict:
    try:
        with open(_queue_path(), encoding="utf-8") as f:
            raw = json.load(f)
    except (OSError, ValueError):
        raw = {}
    return {
        "queue": [int(p) for p in raw.get("queue", [])],
        "priority": raw.get("priority"),
        "current": raw.get("current"),
    }


def _write_queue(q: dict) -> None:
    refresh.STATE_DIR.mkdir(parents=True, exist_ok=True)
    path = _queue_path()
    tmp = path.with_suffix(".tmp")
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(q, f)
    os.replace(tmp, path)


def request(profile_ids: list[int], priority: int | None = None) -> None:
    """
    Mette in coda i profili (in fondo). Con `priority` il profilo passa in testa e,
    se il motore sta lavorando su un altro, quest'ultimo viene interrotto al prossimo passo.
    Avvia il motore se non è già attivo.
    """
    if is_demo_mode():
        return
    q = _read_queue()
    if not engine_alive():
        q["current"] = None      # un motore morto non sta lavorando su nessun profilo
    ids = q["queue"]
    for pid in profile_ids:
        if pid not in ids and pid != q["current"]:
            ids.append(pid)
    if priority is not None and priority != q["current"]:
        if priority in ids:
            ids.remove(priority)
        ids.insert(0, priority)
        q["priority"] = priority
    # Prima scrivo la coda, poi controllo il motore: vedi il commento in main() sul congedo.
    _write_queue(q)
    for pos, pid in enumerate(ids, 1):
        if not refresh.is_running(pid):
            # Azzera eventuali flag stale di una corsa precedente interrotta (evita che il
            # nuovo heartbeat resusciti un vecchio running=True con started_ts di giorni fa).
            refresh._write(
                pid,
                running=False,
                queued=True,
                error=None,
                started_ts=None,
                started_at=None,
                stage=f"In coda (posizione {pos})",
            )
    if ids:
        _ensure_running()


def start_on_boot() -> None:
    """All'avvio del server: accoda i profili attivi, dal più usato di recente. Una volta per processo."""
    if is_demo_mode():
        return
    global _BOOTED
    if _BOOTED:
        return
    _BOOTED = True
    days = int(load_settings().get("scraping", {}).get("active_profile_days", 14))
    try:
        ids = [row[0] for row in active_profiles(days)]
    except Exception:  # noqa: BLE001 - il server parte anche se il DB non risponde ora
        logger.warning("Could not read active profiles at boot", exc_info=True)
        return
    if ids:
        request(ids)


# ─── lock del motore ──────────────────────────────────────────────────────────

def _pid_alive(pid: int) -> bool:
    """True se il processo esiste ancora. Non usa os.kill su Windows (lì termina il processo)."""
    if sys.platform != "win32":
        try:
            os.kill(pid, 0)
        except ProcessLookupError:
            return False
        except PermissionError:
            return True
        return True
    import ctypes
    PROCESS_QUERY_LIMITED_INFORMATION = 0x1000
    STILL_ACTIVE = 259
    kernel32 = ctypes.windll.kernel32
    handle = kernel32.OpenProcess(PROCESS_QUERY_LIMITED_INFORMATION, False, pid)
    if not handle:
        return False
    try:
        code = ctypes.c_ulong()
        kernel32.GetExitCodeProcess(handle, ctypes.byref(code))
        return code.value == STILL_ACTIVE
    finally:
        kernel32.CloseHandle(handle)


def engine_alive() -> bool:
    """
    True se un motore è attivo: il lock è stato rinnovato negli ultimi STALE_AFTER
    e il processo indicato nel lock esiste ancora. Un motore morto di colpo (crash
    nativo) non blocca quindi le richieste successive.
    """
    if is_demo_mode():
        return False
    path = _lock_path()
    if not path.exists():
        return False
    if time.time() - path.stat().st_mtime >= STALE_AFTER.total_seconds():
        return False
    try:
        pid = int(path.read_text(encoding="utf-8").strip() or 0)
    except (OSError, ValueError):
        return True          # lock appena creato, il processo non ha ancora scritto il pid
    return pid == 0 or _pid_alive(pid)


def _take_lock() -> bool:
    """Crea il lock in modo esclusivo. False se un motore è già attivo."""
    refresh.STATE_DIR.mkdir(parents=True, exist_ok=True)
    path = _lock_path()
    for _ in range(2):
        try:
            fd = os.open(path, os.O_CREAT | os.O_EXCL | os.O_WRONLY)
        except FileExistsError:
            if engine_alive():
                return False
            path.unlink(missing_ok=True)   # lock orfano: il motore precedente non c'è più
            continue
        os.write(fd, str(os.getpid()).encode())
        os.close(fd)
        return True
    return False


def _touch_lock() -> None:
    try:
        os.utime(_lock_path())
    except OSError:
        pass


def _release_lock() -> None:
    """Rilascia il lock solo se è nostro: un altro motore potrebbe averlo preso nel frattempo."""
    path = _lock_path()
    try:
        owner = path.read_text(encoding="utf-8").strip()
    except OSError:
        return
    if owner in ("", str(os.getpid())):
        path.unlink(missing_ok=True)


def _ensure_running() -> bool:
    """Avvia il motore in un processo separato, se non è già attivo. True se l'ha avviato."""
    if engine_alive() or not _take_lock():
        return False
    flags = 0
    if sys.platform == "win32":
        flags = subprocess.CREATE_NO_WINDOW | subprocess.CREATE_NEW_PROCESS_GROUP
    log_path = refresh.STATE_DIR / "engine.log"
    # faulthandler: se il motore muore per un crash nativo, lo stack finisce in engine.log
    with open(log_path, "a", encoding="utf-8") as log:
        proc = subprocess.Popen(
            [sys.executable, "-X", "faulthandler", "-m", "ingestion.prep_engine"],
            cwd=str(refresh.ROOT), stdout=log, stderr=subprocess.STDOUT,
            creationflags=flags, close_fds=True,
        )
    _lock_path().write_text(str(proc.pid), encoding="utf-8")
    logger.info("Preparation engine started (pid %d)", proc.pid)
    return True


# ─── lavoro (processo del motore) ─────────────────────────────────────────────

def _should_yield(profile_id: int) -> bool:
    """Chiamato tra due passi: rinnova il lock e dice se un altro profilo ha la priorità."""
    _touch_lock()
    priority = _read_queue()["priority"]
    return priority is not None and priority != profile_id


def _pop_next() -> int | None:
    q = _read_queue()
    if not q["queue"]:
        return None
    pid = q["queue"].pop(0)
    if q["priority"] == pid:
        q["priority"] = None
    q["current"] = pid
    _write_queue(q)
    return pid


def _set_current(pid: int | None) -> None:
    q = _read_queue()
    q["current"] = pid
    _write_queue(q)


def _requeue_preempted(pid: int) -> None:
    """Rimette in coda il profilo interrotto, subito dopo quello che ha la priorità."""
    q = _read_queue()
    ids = q["queue"]
    at = 1 if (q["priority"] is not None and ids and ids[0] == q["priority"]) else 0
    ids.insert(at, pid)
    q["current"] = None
    _write_queue(q)
    refresh._write(pid, queued=True, stage="In coda: riprende dopo l'altro profilo")


def _run_profile(profile_id: int, cfg: dict) -> str:
    profile = get_profile(profile_id)
    if profile is None:
        logger.warning("Profile %d not found, skipped", profile_id)
        return DONE
    scrape = should_refresh(profile_id, cfg)
    return run_refresh(profile_id, profile.profile_text, profile.onboarding_answers, cfg,
                       scrape=scrape, should_stop=lambda: _should_yield(profile_id),
                       filters=profile.digest_filters)


def _preload_model() -> None:
    """Carica il modello di embedding qui, una volta, invece che nel server."""
    try:
        from ingestion.embedder import _get_model
        _get_model()
    except Exception:  # noqa: BLE001 - senza modello si prepara comunque quello che non lo richiede
        logger.warning("Embedding model not available", exc_info=True)


def main() -> int:
    from db.logging_config import initialize_logging
    initialize_logging()
    cfg = load_settings()

    # Un motore precedente morto a metà lascia "current" acceso: lo azzero, altrimenti
    # quel profilo non si potrebbe più accodare.
    _set_current(None)

    # Ordine di import: pandas/pyarrow (e jobspy, via lo scraper) PRIMA di torch. Su Windows
    # importare torch e poi pyarrow fa crashare il processo (access violation, verificato):
    # il motore moriva subito dopo "ready". Nel server non succede perché streamlit importa
    # pyarrow per primo.
    import ingestion.scraper  # noqa: F401

    started = time.time()
    _preload_model()
    logger.info("Preparation engine ready (model loaded in %.1f s)", time.time() - started)

    try:
        while True:
            pid = _pop_next()
            if pid is None:
                # Congedo: prima rilascio il lock, poi ricontrollo la coda. Chi accoda
                # scrive la coda prima di controllare il lock, quindi nessun profilo resta
                # fermo: o lo vedo qui, o chi lo ha accodato avvia un motore nuovo.
                _release_lock()
                if _read_queue()["queue"] and _take_lock():
                    continue
                return 0
            status = _run_profile(pid, cfg)
            if status == PREEMPTED:
                _requeue_preempted(pid)
            else:
                _set_current(None)
    except Exception:  # noqa: BLE001 - il motore non deve lasciare il lock acceso
        logger.error("Preparation engine crashed", exc_info=True)
        _set_current(None)
        return 1
    finally:
        # Qualunque uscita (anche un'eccezione non prevista) libera il lock.
        # Rilasciarlo due volte non è un problema: unlink(missing_ok=True).
        _release_lock()


if __name__ == "__main__":
    if str(refresh.ROOT) not in sys.path:
        sys.path.insert(0, str(refresh.ROOT))
    sys.exit(main())
