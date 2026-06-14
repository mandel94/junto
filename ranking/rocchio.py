"""
Aggiornamento del vettore profilo con l'algoritmo di Rocchio.

Formula:
  new_vec = alpha * seed + beta * mean(positivi) - gamma * mean(negativi)

Il vettore risultante viene ri-normalizzato e salvato in user_profile.
I rating == 3 (neutrali) non spostano il vettore.
"""
import logging

import numpy as np

from db.connection import get_connection

logger = logging.getLogger(__name__)


def update_profile_embedding(
    profile_id: int,
    alpha: float = 1.0,
    beta: float = 0.8,
    gamma: float = 0.5,
) -> np.ndarray:
    """
    Ricalcola il profile_embedding con Rocchio e lo salva nel DB.
    Restituisce il nuovo vettore normalizzato.
    """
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
            seed_vec = np.array(row[0], dtype=float)

            # feedback positivi (rating >= 4)
            cur.execute(
                """
                SELECT j.embedding
                FROM feedback f
                JOIN jobs j ON j.id = f.job_id
                WHERE f.rating >= 4 AND j.embedding IS NOT NULL
                """,
            )
            pos_rows = cur.fetchall()

            # feedback negativi (rating <= 2)
            cur.execute(
                """
                SELECT j.embedding
                FROM feedback f
                JOIN jobs j ON j.id = f.job_id
                WHERE f.rating <= 2 AND j.embedding IS NOT NULL
                """,
            )
            neg_rows = cur.fetchall()

        new_vec = alpha * seed_vec

        if pos_rows:
            pos_matrix = np.array([r[0] for r in pos_rows], dtype=float)
            new_vec += beta * pos_matrix.mean(axis=0)

        if neg_rows:
            neg_matrix = np.array([r[0] for r in neg_rows], dtype=float)
            new_vec -= gamma * neg_matrix.mean(axis=0)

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
