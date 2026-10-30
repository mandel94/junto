"""
Gestione dei profili: elenco, creazione, eliminazione e profilo attivo.

Ogni profilo è un ambiente separato: vede solo i propri annunci (profile_jobs),
i propri voti (feedback.profile_id), le proprie sessioni e il proprio modello.
Il profilo attivo vive in st.session_state["profile_id"]: è la "sessione di login".
"""
from dataclasses import dataclass
from datetime import datetime

import streamlit as st

from db.connection import get_connection

ACTIVE_KEY = "profile_id"


@dataclass(frozen=True)
class Profile:
    id: int
    name: str
    onboarding_answers: dict
    profile_text: str
    model_phase: str


def list_profiles() -> list[Profile]:
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, onboarding_answers, profile_text, model_phase "
                "FROM user_profile ORDER BY id"
            )
            rows = cur.fetchall()
    finally:
        conn.close()
    return [
        Profile(
            id=r[0],
            name=r[1] or f"Profilo {r[0]}",
            onboarding_answers=r[2] if isinstance(r[2], dict) else {},
            profile_text=r[3] or "",
            model_phase=r[4] or "rocchio",
        )
        for r in rows
    ]


def get_profile(profile_id: int) -> Profile | None:
    return next((p for p in list_profiles() if p.id == profile_id), None)


def get_active_profile() -> Profile | None:
    """Profilo selezionato in questa sessione del browser, se esiste ancora nel DB."""
    pid = st.session_state.get(ACTIVE_KEY)
    if pid is None:
        return None
    profile = get_profile(pid)
    if profile is None:          # profilo cancelato da un'altra sessione
        st.session_state.pop(ACTIVE_KEY, None)
    return profile


def set_active_profile(profile_id: int) -> None:
    st.session_state[ACTIVE_KEY] = profile_id
    touch_active(profile_id)
    # Stato di pagina legato al profilo precedente: si ricostruisce da zero
    for key in ["digest_ids", "digest_index", "digest_session_id", "digest_scores",
                "prefetch_buffer", "last_action", "profile_skills", "prep_requested"]:
        st.session_state.pop(key, None)


def clear_active_profile() -> None:
    st.session_state.pop(ACTIVE_KEY, None)
    for key in ["digest_ids", "digest_index", "digest_session_id", "digest_scores",
                "prefetch_buffer", "last_action", "profile_skills", "prep_requested"]:
        st.session_state.pop(key, None)


def create_profile(name: str, answers: dict, profile_text: str, embedding) -> int:
    """Crea un nuovo profilo. Non tocca quelli esistenti. Restituisce il nuovo id."""
    import json

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO user_profile (name, onboarding_answers, profile_text,
                                          profile_embedding, model_phase)
                VALUES (%s, %s, %s, %s, 'rocchio')
                RETURNING id
                """,
                (name.strip() or "Nuovo profilo", json.dumps(answers, ensure_ascii=False),
                 profile_text, embedding.tolist()),
            )
            new_id = cur.fetchone()[0]
        conn.commit()
        return new_id
    finally:
        conn.close()


def delete_profile(profile_id: int) -> None:
    """
    Elimina un profilo e tutti i suoi dati (voti, sessioni, modelli, appartenenze).
    Gli annunci restano nell'archivio condiviso: sono solo scollegati da questo profilo.
    """
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM user_profile WHERE id = %s", (profile_id,))
        conn.commit()
    finally:
        conn.close()


def touch_active(profile_id: int) -> None:
    """Registra che il profilo è stato selezionato adesso (il cron lo considera attivo)."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE user_profile SET last_active_at = now() WHERE id = %s", (profile_id,))
        conn.commit()
    finally:
        conn.close()


MODEL_PHASES = ("rocchio", "lgbm")


def set_model_phase(profile_id: int, phase: str) -> None:
    """Sceglie il modello di ranking attivo ('rocchio' o 'lgbm'). Lo decide solo l'utente."""
    if phase not in MODEL_PHASES:
        raise ValueError(f"Modello sconosciuto: {phase!r}")
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE user_profile SET model_phase = %s, updated_at = now() WHERE id = %s",
                (phase, profile_id),
            )
        conn.commit()
    finally:
        conn.close()


def has_model_checkpoint(profile_id: int) -> bool:
    """True se per il profilo esiste almeno un modello LightGBM addestrato e salvato."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT EXISTS (SELECT 1 FROM model_checkpoints WHERE profile_id = %s)", (profile_id,))
            return bool(cur.fetchone()[0])
    finally:
        conn.close()


def mark_refreshed(profile_id: int) -> None:
    """Registra uno scraping completato per il profilo (base del limite di frequenza)."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE user_profile SET last_refreshed_at = now() WHERE id = %s", (profile_id,))
        conn.commit()
    finally:
        conn.close()


def get_last_refreshed(profile_id: int):
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT last_refreshed_at FROM user_profile WHERE id = %s", (profile_id,))
            row = cur.fetchone()
    finally:
        conn.close()
    return row[0] if row else None


def active_profiles(days: int) -> list[tuple]:
    """(id, name, profile_text, onboarding_answers) dei profili selezionati negli ultimi `days` giorni, dal più recente."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                SELECT id, name, profile_text, onboarding_answers FROM user_profile
                WHERE last_active_at >= now() - make_interval(days => %s)
                ORDER BY last_active_at DESC
                """,
                (days,),
            )
            return cur.fetchall()
    finally:
        conn.close()


def db_now() -> datetime:
    """Ora del database (naive). Usarla per confrontare timestamp salvati nel DB: il DB lavora in UTC."""
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT now()::timestamp")
            return cur.fetchone()[0]
    finally:
        conn.close()
