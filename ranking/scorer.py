"""
Scoring dei job: cosine similarity (fase Rocchio) o LightGBM (fase lgbm).
La funzione pubblica principale è get_scores(profile_id).
"""
import logging
from datetime import date as date_type
import streamlit as st

import numpy as np
import pandas as pd

from app_config import load_settings
from demo.mode import is_demo_mode
from demo.store import get_demo_store
from ranking.filters import filter_clause
from ranking.freshness import freshness_clause
from db.connection import get_connection, vec_to_list
from ranking.features import SOURCE_MAP, seniority_match
from ranking.lgbm_client import predict as predict_lgbm

logger = logging.getLogger(__name__)

FEATURE_COLS = [
    "sim_score",
    "title_sim",
    "is_remote",
    "salary_match",
    "seniority_match",
    "days_since_posted",
    "source_id",
]


# ─── funzione pubblica ────────────────────────────────────────────────────────

def score_to_match_pct(score: float, model_phase: str = "rocchio") -> int:
    """
    Converte uno score grezzo in percentuale assoluta di corrispondenza (0-100).

    - Fase base (`rocchio`): cosine similarity in [0, 1] -> 0..100%.
    - Fase personalizzata (`lgbm`): LGBMRegressor addestrato su target [-1.0, 1.0]
      (voti 1..5 mappati linearmente in ranking/trainer.py) -> (score + 1) / 2 -> 0..100%.
    """
    value = float(score)
    if (model_phase or "").lower() in ("lgbm", "lightgbm"):
        normalized = (value + 1.0) / 2.0
    else:
        normalized = value
    return int(round(max(0.0, min(1.0, normalized)) * 100))


# @st.cache_data()
def get_scores_with_phase(profile_id: int) -> tuple[dict[int, float], str]:
    """
    Restituisce ({job_id: score}, fase_effettiva) per tutti i job non ancora valutati.
    La fase effettiva ('lgbm' o 'rocchio') riflette il modello realmente usato,
    anche in caso di fallback da LightGBM a Rocchio.
    """
    if is_demo_mode():
        return get_demo_store().get_scores_with_phase(profile_id)
    logger.info("Computing scores for profile_id=%d", profile_id)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT profile_embedding, model_phase, onboarding_answers FROM user_profile WHERE id = %s",
                (profile_id,),
            )
            row = cur.fetchone()
            if not row:
                logger.warning("Profile not found (id=%d)", profile_id)
                return {}, "rocchio"
            profile_embedding = np.array(vec_to_list(row[0]), dtype=float)
            model_phase = row[1]
            profile_data = row[2] if isinstance(row[2], dict) else {}
            logger.debug("Profile loaded: model_phase=%s", model_phase)

            job_ids = candidate_job_ids(cur, profile_id)

        logger.info("Found %d unrated jobs to score", len(job_ids))
        if not job_ids:
            logger.debug("No unrated jobs available for scoring")
            return {}, model_phase or "rocchio"

        if model_phase == "lgbm":
            logger.debug("Using LightGBM scoring")
            blob = _load_lgbm_blob(conn, profile_id)
            if blob:
                conn.close()
                try:
                    result = _score_lgbm(job_ids, profile_embedding, blob, profile_data)
                    logger.info("LightGBM scoring complete: %d scores computed", len(result))
                    return result, "lgbm"
                except Exception:
                    # Il digest deve comunque mostrarsi: si ripiega su Rocchio e l'errore resta nel log
                    logger.error("LightGBM scoring failed, falling back to Rocchio", exc_info=True)
            else:
                logger.warning("LightGBM blob not found, falling back to Rocchio")

        logger.debug("Using Rocchio scoring")
        conn.close()
        result = _score_rocchio(job_ids, profile_embedding)
        logger.info("Rocchio scoring complete: %d scores computed", len(result))
        return result, "rocchio"

    except Exception as exc:
        logger.error("Error in get_scores", exc_info=True)
        raise
    finally:
        if not conn.closed:
            conn.close()


def get_scores(profile_id: int) -> dict[int, float]:
    """
    Restituisce {job_id: score} per tutti i job non ancora valutati.
    Sceglie automaticamente Rocchio o LightGBM in base a model_phase.
    """
    scores, _ = get_scores_with_phase(profile_id)
    return scores


# ─── selezione dei candidati ─────────────────────────────────────────────────

def candidate_job_ids(cur, profile_id: int) -> list[int]:
    """
    Annunci da mostrare nel digest di UN profilo:
      - appartengono al profilo (profile_jobs) e hanno embedding;
      - non ancora valutati/salvati da questo profilo;
      - "rimandati" (skip) solo se il cooldown è scaduto;
      - ancora probabilmente aperti per questo profilo (ranking/freshness.py).
    Riceve un cursore, così il test può eseguirla dentro una transazione annullata.
    """
    cooldown_days = int(load_settings().get("digest", {}).get("skip_cooldown_days", 7))
    fresh_sql, fresh_params = freshness_clause()
    cur.execute("SELECT digest_filters FROM user_profile WHERE id = %s", (profile_id,))
    row = cur.fetchone()
    filter_sql, filter_params = filter_clause(row[0] if row else None)
    cur.execute(
        """
        SELECT j.id FROM profile_jobs pj
        JOIN jobs j ON j.id = pj.job_id
        LEFT JOIN feedback f ON f.job_id = j.id AND f.profile_id = pj.profile_id
        WHERE pj.profile_id = %s
          AND j.embedding IS NOT NULL
          AND (
                f.id IS NULL
                OR (f.rating IS NULL
                    AND NOT COALESCE(f.was_bookmarked, FALSE)
                    AND COALESCE(f.was_skipped, FALSE)
                    AND f.rated_at < now() - make_interval(days => %s))
          )
          {fresh_sql}
          {filter_sql}
        """.format(fresh_sql=fresh_sql, filter_sql=filter_sql),
        (profile_id, cooldown_days, *fresh_params, *filter_params),
    )
    return [r[0] for r in cur.fetchall()]


# ─── Rocchio ──────────────────────────────────────────────────────────────────

def _score_rocchio(job_ids: list[int], profile_embedding: np.ndarray) -> dict[int, float]:
    logger.debug("Scoring %d jobs using Rocchio (cosine similarity)", len(job_ids))
    conn = get_connection()
    scores = {}
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, embedding FROM jobs WHERE id = ANY(%s) AND embedding IS NOT NULL",
                (job_ids,),
            )
            for job_id, emb in cur.fetchall():
                scores[job_id] = _cosine(profile_embedding, np.array(vec_to_list(emb), dtype=float))
    finally:
        conn.close()
    logger.debug("Rocchio: computed scores for %d jobs", len(scores))
    return scores


# ─── LightGBM ─────────────────────────────────────────────────────────────────

def _score_lgbm(
    job_ids: list[int],
    profile_embedding: np.ndarray,
    model_blob: bytes,
    profile_data: dict,
) -> dict[int, float]:
    logger.debug("Scoring %d jobs using LightGBM model", len(job_ids))
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, embedding, is_remote, salary_min, salary_max,
                       date_posted, source, title, heuristic_tags
                FROM jobs WHERE id = ANY(%s) AND embedding IS NOT NULL
                """,
                (job_ids,),
            )
            rows = cur.fetchall()
    finally:
        conn.close()

    if not rows:
        logger.debug("No jobs with embeddings found for LightGBM scoring")
        return {}

    logger.debug("Feature extraction for %d jobs", len(rows))
    today = date_type.today()
    sal_min_pref = float(profile_data.get("salary_min") or 0)
    sal_max_pref = float(profile_data.get("salary_max") or 999_999)
    profile_target = profile_data.get("seniority_target")

    # calcola title_sim in batch (import lazy: sentence-transformers è pesante)
    from ingestion.embedder import embed_texts
    titles = [f"query: {r[7] or ''}" for r in rows]
    logger.debug("Computing title embeddings for %d jobs", len(titles))
    title_embs = embed_texts(titles)

    features, ids = [], []
    for i, row in enumerate(rows):
        job_id, emb, is_remote, sal_min, sal_max, date_posted, source, _title, tags = row
        emb_vec = np.array(vec_to_list(emb), dtype=float)

        sim_score = _cosine(profile_embedding, emb_vec)
        title_sim = _cosine(profile_embedding, title_embs[i])
        is_remote_feat = int(bool(is_remote))

        if sal_min is not None and sal_max is not None:
            salary_match = 1 if (float(sal_min) <= sal_max_pref and float(sal_max) >= sal_min_pref) else 0
        else:
            salary_match = -1

        days = (today - date_posted).days if date_posted else 30
        source_id = SOURCE_MAP.get(str(source), -1)
        seniority = seniority_match(tags, profile_target)

        features.append([sim_score, title_sim, is_remote_feat, salary_match, seniority, days, source_id])
        ids.append(job_id)

    X = pd.DataFrame(features, columns=FEATURE_COLS)
    logger.debug("Making predictions with LightGBM")
    preds = predict_lgbm(model_blob, X.to_numpy(dtype=float))
    result = {job_id: float(score) for job_id, score in zip(ids, preds)}
    logger.debug("LightGBM: computed scores for %d jobs", len(result))
    return result


# ─── helpers ──────────────────────────────────────────────────────────────────

def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / denom) if denom > 0 else 0.0


def _load_lgbm_blob(conn, profile_id: int) -> bytes | None:
    logger.debug("Loading LightGBM model blob from database")
    with conn.cursor() as cur:
        cur.execute(
            "SELECT model_blob FROM model_checkpoints WHERE profile_id = %s "
            "ORDER BY val_ndcg DESC LIMIT 1",
            (profile_id,),
        )
        row = cur.fetchone()
    if row:
        logger.debug("LightGBM model loaded successfully")
        return row[0]
    else:
        logger.debug("No LightGBM model checkpoint found in database")
        return None
