"""
Gestione dei profili: elenco, creazione, eliminazione e profilo attivo.

Ogni profilo è un ambiente separato: vede solo i propri annunci (profile_jobs),
i propri voti (feedback.profile_id), le proprie sessioni e il proprio modello.
Il profilo attivo vive in st.session_state["profile_id"]: è la "sessione di login".
"""
from dataclasses import dataclass, field
from datetime import datetime

import streamlit as st

from db.connection import get_connection
from demo.mode import is_demo_mode
from demo.store import get_demo_store

ACTIVE_KEY = "profile_id"

# Stato della pagina Digest e della sessione legato al profilo: va ricostruito quando cambia profilo
DIGEST_STATE_KEYS = ["digest_ids", "digest_index", "digest_session_id", "digest_scores",
                     "digest_score_phase", "prefetch_buffer", "last_action",
                     "profile_skills", "prep_requested", "demo_refresh_exhausted"]
SESSION_TRANSIENT_KEYS = ["refresh_reloaded", "refresh_summary", "flash",
                          "entering_profile", "creating_profile"]


@dataclass(frozen=True)
class Profile:
    id: int
    name: str
    onboarding_answers: dict
    profile_text: str
    model_phase: str
    digest_filters: dict = field(default_factory=dict)


def _profile_from_record(rec: dict) -> Profile:
    return Profile(
        id=rec["id"],
        name=rec.get("name") or f"Profilo {rec['id']}",
        onboarding_answers=rec["onboarding_answers"] if isinstance(rec.get("onboarding_answers"), dict) else {},
        profile_text=rec.get("profile_text") or "",
        model_phase=rec.get("model_phase") or "rocchio",
        digest_filters=rec["digest_filters"] if isinstance(rec.get("digest_filters"), dict) else {},
    )


def list_profiles() -> list[Profile]:
    if is_demo_mode():
        return [_profile_from_record(r) for r in get_demo_store().list_profile_records()]
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, onboarding_answers, profile_text, model_phase, digest_filters "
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
            digest_filters=r[5] if isinstance(r[5], dict) else {},
        )
        for r in rows
    ]


def reset_digest_state() -> None:
    """Dimentica il digest costruito: alla prossima apertura della pagina si ricostruisce."""
    for key in DIGEST_STATE_KEYS:
        st.session_state.pop(key, None)


def update_name(profile_id: int, name: str) -> None:
    if is_demo_mode():
        get_demo_store().update_name(profile_id, name)
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE user_profile SET name = %s, updated_at = now() WHERE id = %s",
                        (name.strip() or "Nuovo profilo", profile_id))
        conn.commit()
    finally:
        conn.close()


def update_filters(profile_id: int, filters: dict, *, search_again: bool = False) -> None:
    """
    Salva i filtri del digest. Con `search_again` il profilo risulta da riaggiornare, cosi'
    la prossima apertura (o il pulsante di ricerca) cerca annunci nelle nuove zone.
    """
    if is_demo_mode():
        get_demo_store().update_filters(profile_id, filters, search_again=search_again)
        return
    import json
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE user_profile SET digest_filters = %s, updated_at = now() WHERE id = %s",
                (json.dumps(filters, ensure_ascii=False), profile_id),
            )
            if search_again:
                cur.execute("UPDATE user_profile SET last_refreshed_at = NULL WHERE id = %s", (profile_id,))
        conn.commit()
    finally:
        conn.close()


def mark_stale(profile_id: int) -> None:
    """Il profilo risulta da riaggiornare: la prossima preparazione cerca nuovi annunci."""
    if is_demo_mode():
        get_demo_store().mark_stale(profile_id)
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE user_profile SET last_refreshed_at = NULL WHERE id = %s", (profile_id,))
        conn.commit()
    finally:
        conn.close()


def update_answers(profile_id: int, answers: dict, profile_text: str, embedding) -> None:
    """Aggiorna le risposte del profilo con la nuova sintesi e il nuovo embedding."""
    if is_demo_mode():
        get_demo_store().update_answers(profile_id, answers, profile_text, embedding)
        return
    import json
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE user_profile SET onboarding_answers = %s, profile_text = %s, "
                "profile_embedding = %s, updated_at = now() WHERE id = %s",
                (json.dumps(answers, ensure_ascii=False), profile_text, embedding.tolist(), profile_id),
            )
        conn.commit()
    finally:
        conn.close()


def update_profile_text(profile_id: int, profile_text: str) -> None:
    """Aggiorna solo il testo narrativo della sintesi del profilo."""
    if is_demo_mode():
        get_demo_store().update_profile_text(profile_id, profile_text)
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "UPDATE user_profile SET profile_text = %s, updated_at = now() WHERE id = %s",
                (profile_text, profile_id),
            )
        conn.commit()
    finally:
        conn.close()


def get_profile(profile_id: int) -> Profile | None:
    if is_demo_mode():
        rec = get_demo_store().get_profile_record(profile_id)
        return _profile_from_record(rec) if rec else None
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                "SELECT id, name, onboarding_answers, profile_text, model_phase, digest_filters "
                "FROM user_profile WHERE id = %s",
                (profile_id,),
            )
            r = cur.fetchone()
    finally:
        conn.close()
    if not r:
        return None
    return Profile(
        id=r[0],
        name=r[1] or f"Profilo {r[0]}",
        onboarding_answers=r[2] if isinstance(r[2], dict) else {},
        profile_text=r[3] or "",
        model_phase=r[4] or "rocchio",
        digest_filters=r[5] if isinstance(r[5], dict) else {},
    )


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
    reset_digest_state()


def clear_active_profile() -> None:
    """Pulisce in modo atomico lo stato di sessione legato al profilo attivo."""
    st.session_state.pop(ACTIVE_KEY, None)
    reset_digest_state()
    for key in SESSION_TRANSIENT_KEYS:
        st.session_state.pop(key, None)
    for key in [k for k in list(st.session_state.keys())
                if isinstance(k, str) and (k.startswith("flt_") or k.startswith("model_choice_"))]:
        st.session_state.pop(key, None)


def create_profile(name: str, answers: dict, profile_text: str, embedding,
                   filters: dict | None = None) -> int:
    """Crea un nuovo profilo. Non tocca quelli esistenti. Restituisce il nuovo id."""
    if is_demo_mode():
        return get_demo_store().create_profile(name, answers, profile_text, embedding, filters=filters)
    import json

    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute(
                """
                INSERT INTO user_profile (name, onboarding_answers, profile_text,
                                          profile_embedding, model_phase, digest_filters)
                VALUES (%s, %s, %s, %s, 'rocchio', %s)
                RETURNING id
                """,
                (name.strip() or "Nuovo profilo", json.dumps(answers, ensure_ascii=False),
                 profile_text, embedding.tolist(), json.dumps(filters or {}, ensure_ascii=False)),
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
    if is_demo_mode():
        get_demo_store().delete_profile(profile_id)
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM user_profile WHERE id = %s", (profile_id,))
        conn.commit()
    finally:
        conn.close()


def touch_active(profile_id: int) -> None:
    """Registra che il profilo è stato selezionato adesso (il cron lo considera attivo)."""
    if is_demo_mode():
        get_demo_store().touch_active(profile_id)
        return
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
    if is_demo_mode():
        get_demo_store().set_model_phase(profile_id, phase)
        return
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
    if is_demo_mode():
        return False
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT EXISTS (SELECT 1 FROM model_checkpoints WHERE profile_id = %s)", (profile_id,))
            return bool(cur.fetchone()[0])
    finally:
        conn.close()


def mark_refreshed(profile_id: int) -> None:
    """Registra uno scraping completato per il profilo (base del limite di frequenza)."""
    if is_demo_mode():
        get_demo_store().mark_refreshed(profile_id)
        return
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("UPDATE user_profile SET last_refreshed_at = now() WHERE id = %s", (profile_id,))
        conn.commit()
    finally:
        conn.close()


def get_last_refreshed(profile_id: int):
    if is_demo_mode():
        return get_demo_store().get_last_refreshed(profile_id)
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
    if is_demo_mode():
        return get_demo_store().active_profiles(days)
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
    if is_demo_mode():
        return get_demo_store().now()
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("SELECT now()::timestamp")
            return cur.fetchone()[0]
    finally:
        conn.close()
