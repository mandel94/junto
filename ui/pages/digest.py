"""
Pagina principale: flusso di rating quotidiano (Daily Digest).

Flusso:
1. Carica o crea una ranking_session per oggi
2. Seleziona il digest via epsilon-greedy (ranking/selector.py)
3. Mostra una card alla volta con i pulsanti di rating 1–5 + skip + bookmark
4. Dopo ogni rating → scrive in feedback + aggiorna Rocchio
5. A fine sessione mostra un riepilogo
"""
import sys
from pathlib import Path

import streamlit as st

_ROOT = Path(__file__).parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from db.connection import get_connection
from ranking.rocchio import update_profile_embedding
from ranking.selector import build_digest
from ui.components.job_card import render_job_card


# ─── helpers DB ──────────────────────────────────────────────────────────────

def _get_profile():
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT id, model_phase FROM user_profile LIMIT 1")
        row = cur.fetchone()
    conn.close()
    return row  # (id, model_phase)


def _load_jobs(job_ids: list[int]) -> list[dict]:
    if not job_ids:
        return []
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, title, company, location, is_remote, job_type,
                   salary_min, salary_max, salary_currency, description,
                   url, date_posted, source
            FROM jobs WHERE id = ANY(%s)
            """,
            (job_ids,),
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    # preserva l'ordine del digest
    order = {jid: i for i, jid in enumerate(job_ids)}
    return sorted(rows, key=lambda r: order.get(r["id"], 999))


def _save_rating(job_id: int, rating: int, session_id: int) -> None:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO feedback (job_id, rating, was_opened, session_id)
            VALUES (%s, %s, TRUE, %s)
            ON CONFLICT (job_id) DO UPDATE SET rating = EXCLUDED.rating, rated_at = now()
            """,
            (job_id, rating, session_id),
        )
        cur.execute(
            "UPDATE ranking_sessions SET jobs_rated = jobs_rated + 1 WHERE id = %s",
            (session_id,),
        )
    conn.commit()
    conn.close()


def _save_bookmark(job_id: int, session_id: int) -> None:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO feedback (job_id, was_bookmarked, session_id)
            VALUES (%s, TRUE, %s)
            ON CONFLICT (job_id) DO UPDATE SET was_bookmarked = TRUE
            """,
            (job_id, session_id),
        )
    conn.commit()
    conn.close()


def _save_skip(job_id: int) -> None:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            INSERT INTO feedback (job_id, was_skipped)
            VALUES (%s, TRUE)
            ON CONFLICT (job_id) DO UPDATE SET was_skipped = TRUE
            """,
            (job_id,),
        )
    conn.commit()
    conn.close()


def _get_or_create_session(profile_id: int, model_phase: str, n_jobs: int) -> int:
    from datetime import date
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "SELECT id FROM ranking_sessions WHERE session_date = %s LIMIT 1",
            (date.today(),),
        )
        row = cur.fetchone()
        if row:
            session_id = row[0]
        else:
            cur.execute(
                "SELECT updated_at FROM user_profile WHERE id = %s",
                (profile_id,),
            )
            pv = cur.fetchone()
            cur.execute(
                """
                INSERT INTO ranking_sessions (model_phase, jobs_shown, profile_version)
                VALUES (%s, %s, %s) RETURNING id
                """,
                (model_phase, n_jobs, pv[0] if pv else None),
            )
            session_id = cur.fetchone()[0]
    conn.commit()
    conn.close()
    return session_id


def _count_today_ratings() -> dict:
    from datetime import date
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT rating, COUNT(*) FROM feedback
            WHERE rated_at::date = %s AND rating IS NOT NULL
            GROUP BY rating
            """,
            (date.today(),),
        )
        rows = cur.fetchall()
    conn.close()
    return {int(r[0]): int(r[1]) for r in rows}


# ─── pagina ───────────────────────────────────────────────────────────────────

def run() -> None:
    st.title("📋 Daily Digest")

    profile = _get_profile()
    if not profile:
        st.warning("Nessun profilo trovato. Completa prima l'onboarding.")
        return

    profile_id, model_phase = profile

    # Inizializza il digest per questa sessione
    if "digest_ids" not in st.session_state:
        with st.spinner("Seleziono i job di oggi…"):
            digest_ids = build_digest(profile_id)
        st.session_state.digest_ids = digest_ids
        st.session_state.digest_index = 0
        st.session_state.digest_session_id = _get_or_create_session(
            profile_id, model_phase, len(digest_ids)
        )

    digest_ids: list[int] = st.session_state.digest_ids
    idx: int = st.session_state.digest_index
    session_id: int = st.session_state.digest_session_id

    # ── gestione azioni pendenti (rating / skip / bookmark) ───────────────────
    if "pending_rating" in st.session_state:
        job_id, rating = st.session_state.pop("pending_rating")
        _save_rating(job_id, rating, session_id)
        update_profile_embedding(profile_id)
        st.session_state.digest_index += 1
        idx = st.session_state.digest_index
        st.rerun()

    if "pending_skip" in st.session_state:
        job_id = st.session_state.pop("pending_skip")
        _save_skip(job_id)
        st.session_state.digest_index += 1
        idx = st.session_state.digest_index
        st.rerun()

    if "pending_bookmark" in st.session_state:
        job_id = st.session_state.pop("pending_bookmark")
        _save_bookmark(job_id, session_id)
        st.toast("Salvato nei bookmark 🔖")

    total = len(digest_ids)

    # ── sidebar stats ─────────────────────────────────────────────────────────
    with st.sidebar:
        st.caption(f"Modello: **{model_phase.upper()}**")
        st.progress(min(idx / max(total, 1), 1.0), text=f"Oggi: {idx} / {total} ✓")
        today_ratings = _count_today_ratings()
        if today_ratings:
            st.divider()
            st.caption("Distribuzione di oggi")
            for r in range(5, 0, -1):
                cnt = today_ratings.get(r, 0)
                label = {5: "🔥", 4: "👍", 3: "😶", 2: "🤔", 1: "😑"}.get(r, str(r))
                st.caption(f"{label} × {cnt}")

    # ── digest completato ──────────────────────────────────────────────────────
    if idx >= total:
        st.success("Hai completato il digest di oggi! 🎉")
        ratings = _count_today_ratings()
        if ratings:
            st.subheader("Distribuzione rating di oggi")
            import pandas as pd
            df = pd.DataFrame(
                [{"rating": k, "count": v} for k, v in sorted(ratings.items())]
            )
            st.bar_chart(df.set_index("rating"))
        if st.button("🔄 Ricomincia da capo (nuova sessione)"):
            for key in ["digest_ids", "digest_index", "digest_session_id"]:
                st.session_state.pop(key, None)
            st.rerun()
        return

    # ── progress bar ──────────────────────────────────────────────────────────
    st.progress(idx / max(total, 1), text=f"{idx} / {total}")

    # ── card corrente ─────────────────────────────────────────────────────────
    current_id = digest_ids[idx]
    jobs = _load_jobs([current_id])
    if not jobs:
        st.warning("Job non trovato, salto al successivo.")
        st.session_state.digest_index += 1
        st.rerun()
        return

    render_job_card(jobs[0], show_rating=True)

    # ── keyboard shortcut hint ────────────────────────────────────────────────
    st.caption("💡 Suggerimento: usa i pulsanti sopra per valutare — il successivo job si carica in automatico.")
