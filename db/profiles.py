"""
Gestione dei profili: elenco, creazione, eliminazione e profilo attivo.

Ogni profilo è un ambiente separato: vede solo i propri annunci (profile_jobs),
i propri voti (feedback.profile_id), le proprie sessioni e il proprio modello.
Il profilo attivo vive in st.session_state["profile_id"]: è la "sessione di login".
"""
from dataclasses import dataclass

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
    # Stato di pagina legato al profilo precedente: si ricostruisce da zero
    for key in ["digest_ids", "digest_index", "digest_session_id", "digest_scores",
                "prefetch_buffer", "last_action", "profile_skills"]:
        st.session_state.pop(key, None)


def clear_active_profile() -> None:
    st.session_state.pop(ACTIVE_KEY, None)
    for key in ["digest_ids", "digest_index", "digest_session_id", "digest_scores",
                "prefetch_buffer", "last_action", "profile_skills"]:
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
