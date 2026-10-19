"""
Arricchimento LLM in background, senza bloccare la UI.

Un solo registro condiviso (`_PENDING`) tiene traccia dei job in elaborazione:
- il prefetch del Digest e la card corrente non chiamano mai l'LLM due volte
  per lo stesso annuncio;
- la UI può chiedere `is_pending(job_id)` per sapere se aspettare o rinunciare.

Ogni job viene elaborato in un thread daemon, come il PrefetchBuffer.
"""
import logging
import threading

from enrichment.extractor import enrich_jobs

logger = logging.getLogger(__name__)

_LOCK = threading.Lock()
_PENDING: set[int] = set()


def is_pending(job_id: int) -> bool:
    with _LOCK:
        return job_id in _PENDING


def enrich_in_background(job_ids: list[int]) -> list[int]:
    """
    Avvia l'arricchimento per i job indicati, saltando quelli già in corso.
    Restituisce gli id effettivamente avviati. Non blocca.
    """
    started: list[int] = []
    for job_id in job_ids:
        with _LOCK:
            if job_id in _PENDING:
                continue
            _PENDING.add(job_id)
        started.append(job_id)
        threading.Thread(target=_run, args=(job_id,), daemon=True).start()
    return started


def _run(job_id: int) -> None:
    try:
        enrich_jobs([job_id])
    except Exception:
        logger.warning("Background enrichment failed for job %d", job_id, exc_info=True)
    finally:
        with _LOCK:
            _PENDING.discard(job_id)
