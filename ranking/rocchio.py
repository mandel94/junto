"""
Aggiornamento del vettore profilo con l'algoritmo di Rocchio.

Formula:
  new_vec = alpha * seed + beta * mean(positivi) - gamma * mean(negativi)
          + delta * mean(like_reason) - epsilon * mean(dislike_reason)

Il vettore risultante viene ri-normalizzato e salvato in user_profile.
I rating == 3 (neutrali) non spostano il vettore.
"""
import logging
from pathlib import Path

import numpy as np
import yaml

from db.connection import get_connection, vec_to_list

logger = logging.getLogger(__name__)


def _load_rocchio_config() -> dict:
    cfg_path = Path(__file__).parent.parent / "config" / "settings.yaml"
    with open(cfg_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    roc = cfg.get("rocchio", {})
    return {
        "alpha": float(roc.get("alpha", 1.0)),
        "beta": float(roc.get("beta", 0.8)),
        "gamma": float(roc.get("gamma", 0.5)),
        "delta": float(roc.get("delta", roc.get("beta", 0.8))),
        "epsilon": float(roc.get("epsilon", roc.get("gamma", 0.5))),
    }


def update_profile_embedding(
    profile_id: int,
    alpha: float | None = None,
    beta: float | None = None,
    gamma: float | None = None,
    delta: float | None = None,
    epsilon: float | None = None,
) -> np.ndarray:
    """
    Ricalcola il profile_embedding con Rocchio e lo salva nel DB.
    Restituisce il nuovo vettore normalizzato.

    Se i parametri non sono forniti, vengono letti da settings.yaml.
    """
    cfg = _load_rocchio_config()
    if alpha is None:
        alpha = cfg["alpha"]
    if beta is None:
        beta = cfg["beta"]
    if gamma is None:
        gamma = cfg["gamma"]
    if delta is None:
        delta = cfg["delta"]
    if epsilon is None:
        epsilon = cfg["epsilon"]

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT profile_embedding FROM user_profile WHERE id = %s",
                (profile_id,),
            )
            row = cur.fetchone()
            if not row or row[0] is None:
                raise ValueError(f"Nessun profile_embedding per profile_id={profile_id}")
            seed_vec = np.array(vec_to_list(row[0]), dtype=float)

            # feedback positivi (rating >= 4)
            cur.execute(
                """
                SELECT j.embedding
                FROM feedback f
                JOIN jobs j ON j.id = f.job_id
                WHERE f.profile_id = %s AND f.rating >= 4 AND j.embedding IS NOT NULL
                """,
                (profile_id,),
            )
            pos_rows = cur.fetchall()

            # feedback negativi (rating <= 2)
            cur.execute(
                """
                SELECT j.embedding
                FROM feedback f
                JOIN jobs j ON j.id = f.job_id
                WHERE f.profile_id = %s AND f.rating <= 2 AND j.embedding IS NOT NULL
                """,
                (profile_id,),
            )
            neg_rows = cur.fetchall()

            # like_reason embeddings
            cur.execute(
                """
                SELECT like_reason_embedding
                FROM feedback
                WHERE profile_id = %s AND like_reason_embedding IS NOT NULL
                """,
                (profile_id,),
            )
            like_rows = cur.fetchall()

            # dislike_reason embeddings
            cur.execute(
                """
                SELECT dislike_reason_embedding
                FROM feedback
                WHERE profile_id = %s AND dislike_reason_embedding IS NOT NULL
                """,
                (profile_id,),
            )
            dislike_rows = cur.fetchall()

        new_vec = alpha * seed_vec

        if pos_rows:
            pos_matrix = np.array([vec_to_list(r[0]) for r in pos_rows], dtype=float)
            new_vec += beta * pos_matrix.mean(axis=0)

        if neg_rows:
            neg_matrix = np.array([vec_to_list(r[0]) for r in neg_rows], dtype=float)
            new_vec -= gamma * neg_matrix.mean(axis=0)

        if like_rows:
            like_matrix = np.array([vec_to_list(r[0]) for r in like_rows], dtype=float)
            new_vec += delta * like_matrix.mean(axis=0)

        if dislike_rows:
            dislike_matrix = np.array([vec_to_list(r[0]) for r in dislike_rows], dtype=float)
            new_vec -= epsilon * dislike_matrix.mean(axis=0)

        # ri-normalizza
        norm = np.linalg.norm(new_vec)
        if norm > 0:
            new_vec /= norm

        with conn.cursor() as cur:
            cur.execute(
                "UPDATE user_profile SET profile_embedding = %s, updated_at = now() WHERE id = %s",
                (new_vec.tolist(), profile_id),
            )
        conn.commit()
        logger.debug("Rocchio update completato (profile_id=%d).", profile_id)
        return new_vec

    finally:
        conn.close()
