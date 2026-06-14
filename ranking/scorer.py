"""
Scoring dei job: cosine similarity (fase Rocchio) o LightGBM (fase lgbm).
La funzione pubblica principale è get_scores(profile_id).
"""
import logging
import pickle
from datetime import date as date_type

import numpy as np
import pandas as pd

from db.connection import get_connection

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

SOURCE_MAP = {"linkedin": 0, "indeed": 1, "glassdoor": 2, "google": 3}


# ─── funzione pubblica ────────────────────────────────────────────────────────

def get_scores(profile_id: int) -> dict[int, float]:
    """
    Restituisce {job_id: score} per tutti i job non ancora valutati.
    Sceglie automaticamente Rocchio o LightGBM in base a model_phase.
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT profile_embedding, model_phase, onboarding_answers FROM user_profile WHERE id = %s",
                (profile_id,),
            )
            row = cur.fetchone()
            if not row:
                return {}
            profile_embedding = np.array(row[0], dtype=float)
            model_phase = row[1]
            profile_data = row[2] if isinstance(row[2], dict) else {}

            # job senza feedback e con embedding
            cur.execute(
                """
                SELECT j.id FROM jobs j
                LEFT JOIN feedback f ON f.job_id = j.id
                WHERE f.id IS NULL AND j.embedding IS NOT NULL
                """,
            )
            job_ids = [r[0] for r in cur.fetchall()]

        if not job_ids:
            return {}

        if model_phase == "lgbm":
            blob = _load_lgbm_blob(conn)
            if blob:
                conn.close()
                return _score_lgbm(job_ids, profile_embedding, blob, profile_data)

        conn.close()
        return _score_rocchio(job_ids, profile_embedding)

    finally:
        if not conn.closed:
            conn.close()


# ─── Rocchio ──────────────────────────────────────────────────────────────────

def _score_rocchio(job_ids: list[int], profile_embedding: np.ndarray) -> dict[int, float]:
    conn = get_connection()
    scores = {}
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id, embedding FROM jobs WHERE id = ANY(%s) AND embedding IS NOT NULL",
            (job_ids,),
        )
        for job_id, emb in cur.fetchall():
            scores[job_id] = _cosine(profile_embedding, np.array(emb, dtype=float))
    conn.close()
    return scores


# ─── LightGBM ─────────────────────────────────────────────────────────────────

def _score_lgbm(
    job_ids: list[int],
    profile_embedding: np.ndarray,
    model_blob: bytes,
    profile_data: dict,
) -> dict[int, float]:
    model = pickle.loads(model_blob)
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, embedding, is_remote, salary_min, salary_max,
                   date_posted, source, title
            FROM jobs WHERE id = ANY(%s) AND embedding IS NOT NULL
            """,
            (job_ids,),
        )
        rows = cur.fetchall()
    conn.close()

    if not rows:
        return {}

    today = date_type.today()
    sal_min_pref = float(profile_data.get("salary_min") or 0)
    sal_max_pref = float(profile_data.get("salary_max") or 999_999)

    # calcola title_sim in batch
    from ingestion.embedder import embed_texts
    titles = [f"query: {r[7] or ''}" for r in rows]
    title_embs = embed_texts(titles)

    features, ids = [], []
    for i, row in enumerate(rows):
        job_id, emb, is_remote, sal_min, sal_max, date_posted, source, _ = row
        emb_vec = np.array(emb, dtype=float)

        sim_score = _cosine(profile_embedding, emb_vec)
        title_sim = _cosine(profile_embedding, title_embs[i])
        is_remote_feat = int(bool(is_remote))

        if sal_min is not None and sal_max is not None:
            salary_match = 1 if (float(sal_min) <= sal_max_pref and float(sal_max) >= sal_min_pref) else 0
        else:
            salary_match = -1

        days = (today - date_posted).days if date_posted else 30
        source_id = SOURCE_MAP.get(str(source), -1)

        features.append([sim_score, title_sim, is_remote_feat, salary_match, 0, days, source_id])
        ids.append(job_id)

    X = pd.DataFrame(features, columns=FEATURE_COLS)
    preds = model.predict(X)
    return {job_id: float(score) for job_id, score in zip(ids, preds)}


# ─── helpers ──────────────────────────────────────────────────────────────────

def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / denom) if denom > 0 else 0.0


def _load_lgbm_blob(conn) -> bytes | None:
    with conn.cursor() as cur:
        cur.execute(
            "SELECT model_blob FROM model_checkpoints ORDER BY val_ndcg DESC LIMIT 1"
        )
        row = cur.fetchone()
    return row[0] if row else None
