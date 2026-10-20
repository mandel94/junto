"""
Training LightGBM settimanale.
Viene eseguito dal cron weekly_retrain.sh.
Salva il modello nel DB solo se NDCG@10 supera il checkpoint precedente.
"""
import logging
import pickle
from datetime import date as date_type

import lightgbm as lgb
import numpy as np
import pandas as pd
from sklearn.metrics import ndcg_score
from sklearn.model_selection import train_test_split

from db.connection import get_connection, vec_to_list
from ranking.features import SOURCE_MAP, seniority_match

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

RATING_TO_TARGET = {1: -1.0, 2: -0.5, 3: 0.0, 4: 0.5, 5: 1.0}


def maybe_retrain(profile_id: int, min_feedback: int = 30) -> bool:
    """
    Allena LightGBM se ci sono abbastanza feedback.
    Restituisce True se un nuovo modello è stato salvato.
    """
    logger.info("Starting retrain check for profile_id=%d, min_feedback=%d", profile_id, min_feedback)
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT COUNT(*) FROM feedback WHERE rating IS NOT NULL AND profile_id = %s", (profile_id,))
            count = int(cur.fetchone()[0])

        logger.info("Feedback count in database: %d", count)
        if count < min_feedback:
            logger.info("Insufficient feedback (%d/%d). Skipping retrain.", count, min_feedback)
            return False

        with conn.cursor() as cur:
            cur.execute(
                "SELECT profile_embedding, onboarding_answers FROM user_profile WHERE id = %s",
                (profile_id,),
            )
            row = cur.fetchone()
            if not row:
                logger.warning("Profile not found (id=%d).", profile_id)
                return False
            profile_embedding = np.array(vec_to_list(row[0]), dtype=float)
            profile_data = row[1] if isinstance(row[1], dict) else {}

        logger.debug("Building feature matrix from feedback")
        X, y = _build_features(conn, profile_embedding, profile_data, profile_id)
        if len(X) < min_feedback:
            logger.info("Insufficient samples after feature extraction (%d/%d)", len(X), min_feedback)
            return False

        logger.debug("Training/validation split: 80/20")
        X_train, X_val, y_train, y_val = train_test_split(
            X, y, test_size=0.2, random_state=42, stratify=None
        )

        logger.info("Training LightGBM model with %d samples", len(X_train))
        model = lgb.LGBMRegressor(
            n_estimators=200,
            learning_rate=0.05,
            max_depth=5,
            random_state=42,
            verbose=-1,
        )
        model.fit(X_train, y_train)
        logger.debug("Model training complete")

        preds_val = model.predict(X_val)
        ndcg = _compute_ndcg(y_val, preds_val)
        logger.info("New model validation NDCG@10=%.4f (total feedback=%d)", ndcg, count)

        # Confronta con checkpoint precedente
        logger.debug("Retrieving previous checkpoint")
        with conn.cursor() as cur:
            cur.execute(
                "SELECT val_ndcg FROM model_checkpoints WHERE profile_id = %s ORDER BY trained_at DESC LIMIT 1",
                (profile_id,),
            )
            prev_row = cur.fetchone()
        prev_ndcg = float(prev_row[0]) if prev_row else 0.0
        logger.debug("Previous best NDCG@10: %.4f", prev_ndcg)

        if ndcg > prev_ndcg:
            logger.info("Model improved (%.4f > %.4f). Saving checkpoint.", ndcg, prev_ndcg)
            model_blob = pickle.dumps(model)
            with conn.cursor() as cur:
                cur.execute(
                    "INSERT INTO model_checkpoints (profile_id, feedback_count, model_blob, val_ndcg) VALUES (%s, %s, %s, %s)",
                    (profile_id, count, model_blob, ndcg),
                )
                cur.execute(
                    "UPDATE user_profile SET model_phase = 'lgbm', updated_at = now() WHERE id = %s",
                    (profile_id,),
                )
            conn.commit()
            logger.info("Checkpoint saved and model_phase switched to 'lgbm'")
            return True
        else:
            logger.info(
                "Model did not improve (%.4f <= %.4f). Keeping Rocchio phase.", ndcg, prev_ndcg
            )
            return False

    except Exception as exc:
        logger.error("Retrain failed with exception", exc_info=True)
        raise
    finally:
        conn.close()


# ─── helpers ──────────────────────────────────────────────────────────────────

def _build_features(
    conn, profile_embedding: np.ndarray, profile_data: dict, profile_id: int
) -> tuple[pd.DataFrame, np.ndarray]:
    today = date_type.today()
    sal_min_pref = float(profile_data.get("salary_min") or 0)
    sal_max_pref = float(profile_data.get("salary_max") or 999_999)
    profile_target = profile_data.get("seniority_target")

    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT f.job_id, f.rating, j.embedding, j.is_remote,
                   j.salary_min, j.salary_max, j.date_posted, j.source,
                   j.title, j.heuristic_tags
            FROM feedback f
            JOIN jobs j ON j.id = f.job_id
            WHERE f.profile_id = %s AND f.rating IS NOT NULL AND j.embedding IS NOT NULL
            """,
            (profile_id,),
        )
        rows = cur.fetchall()

    if not rows:
        return pd.DataFrame(columns=FEATURE_COLS), np.array([])

    # title_sim come in scorer.py: embedding del titolo (stesso prefisso "query: ")
    from ingestion.embedder import embed_texts
    title_embs = embed_texts([f"query: {r[8] or ''}" for r in rows])

    features, targets = [], []
    for i, row in enumerate(rows):
        job_id, rating, emb, is_remote, sal_min, sal_max, date_posted, source, _title, tags = row
        emb_vec = np.array(vec_to_list(emb), dtype=float)

        sim_score = _cosine(profile_embedding, emb_vec)
        title_sim = _cosine(profile_embedding, title_embs[i])

        if sal_min is not None and sal_max is not None:
            salary_match = 1 if (float(sal_min) <= sal_max_pref and float(sal_max) >= sal_min_pref) else 0
        else:
            salary_match = -1

        days = (today - date_posted).days if date_posted else 30
        source_id = SOURCE_MAP.get(str(source), -1)
        seniority = seniority_match(tags, profile_target)

        features.append([sim_score, title_sim, int(bool(is_remote)), salary_match, seniority, days, source_id])
        targets.append(RATING_TO_TARGET.get(int(rating), 0.0))

    X = pd.DataFrame(features, columns=FEATURE_COLS)
    return X, np.array(targets)


def _cosine(a: np.ndarray, b: np.ndarray) -> float:
    denom = np.linalg.norm(a) * np.linalg.norm(b)
    return float(np.dot(a, b) / denom) if denom > 0 else 0.0


def _compute_ndcg(y_true: np.ndarray, y_pred: np.ndarray, k: int = 10) -> float:
    try:
        # ndcg_score richiede valori non negativi
        y_true_nn = y_true - y_true.min() + 0.01
        y_pred_nn = y_pred - y_pred.min() + 0.01
        score = float(ndcg_score([y_true_nn], [y_pred_nn], k=k))
        logger.debug("NDCG@%d computed: %.4f", k, score)
        return score
    except Exception as exc:
        logger.warning("Failed to compute NDCG metric", exc_info=True)
        return 0.0
