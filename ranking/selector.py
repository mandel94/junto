"""
Selezione epsilon-greedy del digest giornaliero con guardrail geografici e di pertinenza.

  - (1 - epsilon) * N annunci dall'alto della selezione (exploitation)
  - epsilon * N annunci casuali dal pool di exploration filtrato per:
      * parole chiave escluse nei titoli (applicate anche a exploit)
      * filtro geografico del profilo (zone/città selezionate o remoto)
      * soglia minima di affinità semantica (configurabile + >= 40° percentile)
  - Il risultato viene mescolato prima di essere restituito
"""
import logging
import random

import numpy as np

from app_config import load_settings
from db.connection import get_connection
from ranking.filters import geo_terms, normalize
from ranking.scorer import get_scores

logger = logging.getLogger(__name__)


def _passes_title_exclusions(title: str | None, excluded_title_keywords: list[str]) -> bool:
    """True se il titolo non contiene nessuna delle parole chiave escluse."""
    if not excluded_title_keywords:
        return True
    low_title = (title or "").lower()
    return not any(kw.strip().lower() in low_title for kw in excluded_title_keywords if kw and kw.strip())


def _passes_explore_geo(job: dict, filters: dict) -> bool:
    """
    Guardrail geografico per l'exploration: se il profilo ha zone o città configurate,
    accetta solo annunci in quelle zone/città o esplicitamente marcati come remoto.
    """
    terms = geo_terms(filters)
    if not terms:
        return True
    if job.get("is_remote") is True:
        return True
    location = (job.get("location") or "").lower()
    if not location.strip():
        return False
    return any(t in location for t in terms)


def _passes_explore_similarity(score: float, all_scores: list[float], min_similarity: float) -> bool:
    """
    Guardrail di pertinenza semantica per l'exploration:
    richiede punteggio >= soglia minima (per cosine similarity <= 1.0) e >= 40° percentile.
    """
    if not all_scores:
        return True
    p40 = float(np.percentile(all_scores, 40))
    if score < p40:
        return False
    # Per punteggi di similarità coseno (<= 1.0), applica anche la soglia assoluta
    if max(all_scores) <= 1.0 and score < min_similarity:
        return False
    return True


def _load_profile_and_jobs_meta(profile_id: int, job_ids: list[int]) -> tuple[dict, dict[int, dict]]:
    """Carica digest_filters del profilo e metadati essenziali (title, location, is_remote) dei job."""
    if not job_ids:
        return {}, {}
    try:
        conn = get_connection()
    except Exception:  # noqa: BLE001
        return {}, {}
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT digest_filters FROM user_profile WHERE id = %s", (profile_id,))
            row = cur.fetchone()
            filters = normalize(row[0] if row else None)
            cur.execute(
                "SELECT id, title, location, is_remote FROM jobs WHERE id = ANY(%s)",
                (job_ids,),
            )
            meta = {
                r[0]: {"title": r[1], "location": r[2], "is_remote": r[3]}
                for r in cur.fetchall()
            }
        return filters, meta
    except Exception:  # noqa: BLE001
        logger.debug("Could not load selector metadata for profile %d", profile_id, exc_info=True)
        return {}, {}
    finally:
        conn.close()


def build_digest(
    profile_id: int,
    n: int = 20,
    epsilon: float = 0.15,
    exploration_offset: int = 50,
    min_similarity: float | None = None,
    scores: dict[int, float] | None = None,
) -> list[int]:
    """
    Restituisce una lista di job_id da mostrare nella sessione odierna.
    """
    if min_similarity is None:
        min_similarity = float(load_settings().get("digest", {}).get("explore_min_similarity", 0.35))

    logger.info("Building daily digest: profile_id=%d, n=%d, epsilon=%.2f", profile_id, n, epsilon)
    if scores is None:
        scores = get_scores(profile_id)
    if not scores:
        logger.warning("No scores available for digest building")
        return []

    filters, job_meta = _load_profile_and_jobs_meta(profile_id, list(scores.keys()))
    excluded_titles = filters.get("excluded_title_keywords", []) if filters else []

    ranked = sorted(scores.items(), key=lambda x: x[1], reverse=True)
    if excluded_titles and job_meta:
        ranked = [
            (jid, sc)
            for jid, sc in ranked
            if _passes_title_exclusions(job_meta.get(jid, {}).get("title"), excluded_titles)
        ]
    if not ranked:
        return []

    ranked_ids = [job_id for job_id, _ in ranked]
    all_scores = [sc for _, sc in ranked]
    logger.info("Ranked %d jobs total", len(ranked_ids))

    n_exploit = max(1, int(n * (1 - epsilon)))
    n_explore = max(0, n - n_exploit)
    logger.debug("Digest breakdown: %d from exploitation pool, %d from exploration pool", n_exploit, n_explore)

    exploit_pool = ranked_ids[:n_exploit]

    # Pool di exploration: annunci dopo l'offset, oppure la coda se non abbastanza
    raw_explore = ranked_ids[exploration_offset:] if len(ranked_ids) > exploration_offset else ranked_ids[n_exploit:]

    # Guardrail geografico e di affinità semantica sull'exploration
    explore_pool = []
    for jid in raw_explore:
        if not _passes_explore_similarity(scores[jid], all_scores, min_similarity):
            continue
        if filters and job_meta and jid in job_meta:
            if not _passes_explore_geo(job_meta[jid], filters):
                continue
        explore_pool.append(jid)

    explore = random.sample(explore_pool, min(n_explore, len(explore_pool))) if explore_pool and n_explore > 0 else []
    logger.debug("Selected %d exploration jobs from %d eligible", len(explore), len(explore_pool))

    digest = exploit_pool + explore
    random.shuffle(digest)
    logger.info("Daily digest built: %d jobs selected", len(digest))
    return digest
