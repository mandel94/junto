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
from db.profiles import get_active_profile
from demo.mode import is_demo_mode
from demo.store import get_demo_store
from ui.components.job_card import render_job_card
from ui.widgets import render_empty_state, render_page_header


def _load_bookmarked(profile_id: int) -> list[dict]:
    if is_demo_mode():
        return get_demo_store().load_bookmarked(profile_id)
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT j.id, j.title, j.company, j.location, j.is_remote, j.job_type,
                   j.salary_min, j.salary_max, j.salary_currency, j.description,
                   j.url, j.date_posted, j.source,
                   j.heuristic_tags, j.enriched_keypoints, j.enriched_at,
                   f.was_applied, f.rating
            FROM feedback f
            JOIN jobs j ON j.id = f.job_id
            WHERE f.profile_id = %s AND f.was_bookmarked = TRUE
            ORDER BY f.rated_at DESC
            """,
            (profile_id,),
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    return rows


def _toggle_applied(job_id: int, profile_id: int, current: bool) -> None:
    if is_demo_mode():
        get_demo_store().toggle_applied(job_id, profile_id, current)
        return
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE feedback SET was_applied = %s WHERE job_id = %s AND profile_id = %s",
            (not current, job_id, profile_id),
        )
    conn.commit()
    conn.close()


def _remove_bookmark(job_id: int, profile_id: int) -> None:
    """Toglie il salvataggio. Se il job non era stato né valutato né rimandato, torna nel digest."""
    if is_demo_mode():
        get_demo_store().remove_bookmark(job_id, profile_id)
        return
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            "UPDATE feedback SET was_bookmarked = FALSE WHERE job_id = %s AND profile_id = %s",
            (job_id, profile_id),
        )
        cur.execute(
            "DELETE FROM feedback WHERE job_id = %s AND profile_id = %s AND rating IS NULL AND NOT COALESCE(was_skipped, FALSE)",
            (job_id, profile_id),
        )
    conn.commit()
    conn.close()


def run() -> None:
    render_page_header("Salvati", icon="bookmark")

    profile = get_active_profile()
    if profile is None:
        st.info("Seleziona un profilo.")
        return
    profile_id = profile.id
    jobs = _load_bookmarked(profile_id)
    if not jobs:
        render_empty_state(
            "bookmark",
            "Nessun annuncio salvato",
            "Quando trovi un'offerta interessante nel Digest di oggi, premi Salva per ritrovarla qui.",
        )
        nav_pages = st.session_state.get("_nav_pages", {})
        if "digest" in nav_pages:
            _, col_btn, _ = st.columns([2, 2, 2])
            with col_btn:
                if st.button("Torna al Digest", icon=":material/article:", type="primary", width="stretch", key="empty_bookmarked_digest"):
                    st.switch_page(nav_pages["digest"])
        return

    st.caption(f"{len(jobs)} annunci salvati. Segna qui le candidature inviate; "
               "«Rimuovi dai salvati» lo toglie da questa lista senza valutarlo.")
    st.divider()

    for job in jobs:
        job_id = job["id"]
        applied = bool(job.get("was_applied"))

        col_applied, col_remove = st.columns([3, 2])
        with col_applied:
            if st.checkbox(
                "Ho fatto domanda",
                value=applied,
                key=f"applied_{profile_id}_{job_id}",
            ):
                if not applied:
                    _toggle_applied(job_id, profile_id, applied)
                    st.rerun()
            else:
                if applied:
                    _toggle_applied(job_id, profile_id, applied)
                    st.rerun()
        with col_remove:
            if st.button("Rimuovi dai salvati", icon=":material/delete_outline:", key=f"unbookmark_{job_id}",
                         help="Toglie il salvataggio. Non registra alcun voto."):
                _remove_bookmark(job_id, profile_id)
                st.rerun()

        if applied:
            st.markdown(
                '<div class="junto-status-pill junto-status-pill--success" style="margin-bottom:8px;">'
                'Candidatura inviata</div>',
                unsafe_allow_html=True,
            )

        render_job_card(job, show_rating=False)
        st.divider()
