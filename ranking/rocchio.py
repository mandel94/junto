"""
Aggiornamento del vettore profilo con l'algoritmo di Rocchio.

Formula:
  new_vec = alpha * seed + beta * mean(positivi) - gamma * mean(negativi)
          + delta * mean(like_reason) - epsilon * mean(dislike_reason)

Il vettore risultante viene ri-normalizzato e salvato in user_profile.
I rating == 3 (neutrali) non spostano il vettore.
"""
import json
import logging
from pathlib import Path
import threading

import numpy as np
import yaml

from app_config import load_settings
from db.connection import get_connection, vec_to_list
from db.profiles import update_profile_text
from demo.mode import is_demo_mode
from demo.store import get_demo_store
from demo.synthesizer import synthesize_profile_deterministic
from ollama_client import get_ollama_client, get_ollama_model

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

    if is_demo_mode():
        return get_demo_store().update_profile_embedding(
            profile_id,
            alpha=alpha,
            beta=beta,
            gamma=gamma,
            delta=delta,
            epsilon=epsilon,
        )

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


_TEXT_LOCK = threading.Lock()
_PENDING_TEXT_REFRESH: set[int] = set()


def refresh_profile_text(profile_id: int) -> bool:
    """
    Rigenera la sintesi testuale del profilo integrando i dati iniziali e i voti recenti.
    Restituisce True se aggiornata, False se Ollama fallisce o il profilo non esiste.
    In modalità demo usa il generatore deterministico senza chiamare Ollama.
    """
    if is_demo_mode():
        store = get_demo_store()
        rec = store.get_profile_record(profile_id)
        if not rec:
            return False
        likes, dislikes = store.get_likes_and_dislikes(profile_id, limit=12)
        new_text = synthesize_profile_deterministic(
            rec.get("onboarding_answers") or {},
            likes=likes,
            dislikes=dislikes,
        )
        if not new_text:
            return False
        update_profile_text(profile_id, new_text)
        logger.info("Sintesi deterministica del profilo demo %d aggiornata in base ai voti", profile_id)
        return True

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT onboarding_answers, profile_text FROM user_profile WHERE id = %s",
                (profile_id,),
            )
            row = cur.fetchone()
            if not row:
                return False
            answers = row[0] if isinstance(row[0], dict) else {}

            cur.execute(
                """
                SELECT j.title, j.company, f.like_reason
                FROM feedback f
                JOIN jobs j ON j.id = f.job_id
                WHERE f.profile_id = %s
                  AND (f.rating >= 4 OR NULLIF(btrim(f.like_reason), '') IS NOT NULL)
                ORDER BY (NULLIF(btrim(f.like_reason), '') IS NOT NULL) DESC,
                         f.rated_at DESC NULLS LAST
                LIMIT 12
                """,
                (profile_id,),
            )
            likes = [
                {"titolo": r[0], "azienda": r[1], "mi_piace_perche": r[2]}
                for r in cur.fetchall()
            ]

            cur.execute(
                """
                SELECT j.title, j.company, f.dislike_reason
                FROM feedback f
                JOIN jobs j ON j.id = f.job_id
                WHERE f.profile_id = %s
                  AND (f.rating <= 2 OR NULLIF(btrim(f.dislike_reason), '') IS NOT NULL)
                ORDER BY (NULLIF(btrim(f.dislike_reason), '') IS NOT NULL) DESC,
                         f.rated_at DESC NULLS LAST
                LIMIT 12
                """,
                (profile_id,),
            )
            dislikes = [
                {"titolo": r[0], "azienda": r[1], "non_mi_piace_perche": r[2]}
                for r in cur.fetchall()
            ]
    finally:
        conn.close()

    prompt = (
        "Scrivi una sintesi chiara e naturale in italiano (seconda persona, es. 'Cerchi...', "
        "'Hai esperienza in...'), massimo 180 parole, senza gergo tecnico e senza trattini lunghi. "
        "Integra i dati del profilo iniziale con le preferenze reali emerse dagli annunci apprezzati, "
        "da quelli scartati e dai motivi espliciti indicati dall'utente ('mi_piace_perche' e "
        "'non_mi_piace_perche').\n\n"
        f"DATI PROFILO: {json.dumps(answers, ensure_ascii=False)}\n"
        f"PREFERENZE POSITIVE: {json.dumps(likes, ensure_ascii=False)}\n"
        f"PREFERENZE NEGATIVE: {json.dumps(dislikes, ensure_ascii=False)}"
    )

    try:
        client = get_ollama_client()
        response = client.chat(
            model=get_ollama_model(),
            messages=[{"role": "user", "content": prompt}],
            options={"num_predict": 320, "temperature": 0.2},
        )
        new_text = response["message"]["content"].strip().replace("\u2014", "-")
        if not new_text:
            return False
        update_profile_text(profile_id, new_text)
        logger.info("Sintesi del profilo %d aggiornata in base ai voti", profile_id)
        return True
    except Exception as exc:  # noqa: BLE001 - fallimento LLM silenzioso, non blocca i voti
        logger.warning("Rigenerazione sintesi profilo %d fallita: %s", profile_id, exc)
        return False


def maybe_refresh_profile_text_in_background(profile_id: int, *, is_new_rating: bool = True) -> bool:
    """
    Avvia in background la rigenerazione di profile_text ogni N nuovi voti (da settings.yaml).
    Non blocca la UI. Restituisce True se il thread e' stato avviato.
    """
    if not is_new_rating:
        return False
    every_n = int(
        (load_settings().get("digest", {}) or {}).get("profile_text_refresh_every_n_votes", 10)
    )
    if every_n <= 0:
        return False

    if is_demo_mode():
        count = get_demo_store().count_ratings(profile_id)
        if count <= 0 or count % every_n != 0:
            return False
        return refresh_profile_text(profile_id)

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT COUNT(*) FROM feedback WHERE profile_id = %s AND rating IS NOT NULL",
                (profile_id,),
            )
            count = int(cur.fetchone()[0])
    finally:
        conn.close()

    if count <= 0 or count % every_n != 0:
        return False

    with _TEXT_LOCK:
        if profile_id in _PENDING_TEXT_REFRESH:
            return False
        _PENDING_TEXT_REFRESH.add(profile_id)

    def _worker() -> None:
        try:
            refresh_profile_text(profile_id)
        finally:
            with _TEXT_LOCK:
                _PENDING_TEXT_REFRESH.discard(profile_id)

    threading.Thread(target=_worker, daemon=True).start()
    return True
