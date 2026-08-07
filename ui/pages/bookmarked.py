"""
Pagina Bookmarked: lista dei job salvati, con possibilità di marcarli come applicati.
"""
import sys
from pathlib import Path

import streamlit as st

_ROOT = Path(__file__).parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from db.connection import get_connection
from ui.components.job_card import render_job_card


def _load_bookmarked() -> list[dict]:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.id, j.title, j.company, j.location, j.is_remote, j.job_type,
                   j.salary_min, j.salary_max, j.salary_currency, j.description,
                   j.url, j.date_posted, j.source,
                   j.heuristic_tags, j.enriched_keypoints, j.enriched_sentences, j.enriched_at,
                   f.was_applied, f.rating
            FROM feedback f
            JOIN jobs j ON j.id = f.job_id
            WHERE f.was_bookmarked = TRUE
            ORDER BY f.rated_at DESC
            """,
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    return rows


def _toggle_applied(job_id: int, current: bool) -> None:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE feedback SET was_applied = %s WHERE job_id = %s",
            (not current, job_id),
        )
    conn.commit()
    conn.close()


def run() -> None:
    st.title("🔖 Bookmarked")

    jobs = _load_bookmarked()
    if not jobs:
        st.info("Nessun job salvato. Premi 🔖 Salva durante il Daily Digest.")
        return

    st.caption(f"{len(jobs)} job salvati")
    st.divider()

    for job in jobs:
        job_id = job["id"]
        applied = bool(job.get("was_applied"))

        col_applied, col_label = st.columns([1, 6])
        with col_applied:
            if st.checkbox(
                "Ho fatto domanda",
                value=applied,
                key=f"applied_{job_id}",
            ):
                if not applied:
                    _toggle_applied(job_id, applied)
                    st.rerun()
            else:
                if applied:
                    _toggle_applied(job_id, applied)
                    st.rerun()

        with col_label:
            if applied:
                st.success("✅ Candidatura inviata")

        render_job_card(job, show_rating=False)
        st.divider()
