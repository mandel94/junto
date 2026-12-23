"""
Pagina Storico: tutti i job valutati, filtrabili per rating / data / fonte.
"""
import sys
from pathlib import Path

import pandas as pd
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


PAGE_SIZE = 20


def _load_history(profile_id: int, rating_filter: list[int] | None, source_filter: str, limit: int) -> list[dict]:
    """Carica al massimo `limit` valutazioni (più recenti prima), con i filtri applicati."""
    if is_demo_mode():
        return get_demo_store().load_history(profile_id, rating_filter, source_filter, limit)
    conn = get_connection()
    with conn.cursor() as cur:
        conditions = ["f.profile_id = %s", "f.rating IS NOT NULL"]
        params: list = [profile_id]

        if rating_filter:
            conditions.append("f.rating = ANY(%s)")
            params.append(rating_filter)

        if source_filter and source_filter != "Tutte":
            conditions.append("j.source = %s")
            params.append(source_filter.lower())

        where = " AND ".join(conditions)
        params.append(limit)
        cur.execute(
            f"""
            SELECT j.id, j.title, j.company, j.location, j.is_remote, j.job_type,
                   j.salary_min, j.salary_max, j.salary_currency, j.description,
                   j.url, j.date_posted, j.source,
                   j.enriched_keypoints, j.enriched_at,
                   f.rating, f.was_bookmarked, f.was_applied, f.rated_at
            FROM feedback f
            JOIN jobs j ON j.id = f.job_id
            WHERE {where}
            ORDER BY f.rated_at DESC
            LIMIT %s
            """,
            params,
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    return rows


def _count_history(profile_id: int, rating_filter: list[int] | None, source_filter: str) -> int:
    if is_demo_mode():
        return get_demo_store().count_history(profile_id, rating_filter, source_filter)
    conn = get_connection()
    with conn.cursor() as cur:
        conditions = ["f.profile_id = %s", "f.rating IS NOT NULL"]
        params: list = [profile_id]
        if rating_filter:
            conditions.append("f.rating = ANY(%s)")
            params.append(rating_filter)
        if source_filter and source_filter != "Tutte":
            conditions.append("j.source = %s")
            params.append(source_filter.lower())
        cur.execute(
            f"SELECT COUNT(*) FROM feedback f JOIN jobs j ON j.id = f.job_id WHERE {' AND '.join(conditions)}",
            params or None,
        )
        total = int(cur.fetchone()[0])
    conn.close()
    return total


def run() -> None:
    render_page_header("Storico valutazioni", icon="history")

    col1, col2 = st.columns(2)
    with col1:
        rating_filter = st.multiselect(
            "Filtra per voto",
            [1, 2, 3, 4, 5],
            default=[],
            format_func=lambda r: f"Voto {r}",
            placeholder="Tutti i voti",
            key="history_rating_filter",
        )
    with col2:
        source_filter = st.selectbox(
            "Fonte",
            ["Tutte", "LinkedIn", "Indeed", "Glassdoor", "Google"],
            key="history_source_filter",
        )

    # Se cambiano i filtri, si torna alla prima pagina
    filters_key = (tuple(rating_filter), source_filter)
    if st.session_state.get("history_filters") != filters_key:
        st.session_state["history_filters"] = filters_key
        st.session_state["history_limit"] = PAGE_SIZE

    limit = st.session_state.get("history_limit", PAGE_SIZE)
    profile = get_active_profile()
    if profile is None:
        st.info("Seleziona un profilo.")
        return
    total = _count_history(profile.id, rating_filter or None, source_filter)
    jobs = _load_history(profile.id, rating_filter or None, source_filter, limit)

    st.caption(f"Mostro {len(jobs)} di {total} valutazioni")
    st.divider()

    if not jobs:
        has_filters = bool(rating_filter) or (source_filter != "Tutte")
        render_empty_state(
            "history",
            "Nessuna valutazione trovata",
            "Non ci sono annunci che corrispondono ai filtri selezionati."
            if has_filters
            else "Valuta qualche annuncio nel Digest di oggi per ritrovare qui le tue scelte.",
        )
        _, col_btn, _ = st.columns([2, 2, 2])
        with col_btn:
            if has_filters:
                if st.button("Azzera filtri", icon=":material/refresh:", type="primary", width="stretch", key="history_reset_filters"):
                    st.session_state["history_rating_filter"] = []
                    st.session_state["history_source_filter"] = "Tutte"
                    st.session_state["history_limit"] = PAGE_SIZE
                    st.rerun()
            else:
                nav_pages = st.session_state.get("_nav_pages", {})
                if "digest" in nav_pages and st.button("Vai al Digest", icon=":material/article:", type="primary", width="stretch", key="history_to_digest"):
                    st.switch_page(nav_pages["digest"])
        return

    for job in jobs:
        rating = job.get("rating")
        col_r, col_c = st.columns([1, 8])
        with col_r:
            if rating:
                st.markdown(f'<div class="junto-history-rating">{rating}/5</div>', unsafe_allow_html=True)
        with col_c:
            rated_at = job.get("rated_at")
            if rated_at:
                if hasattr(rated_at, "strftime"):
                    st.caption(rated_at.strftime("%d/%m/%Y %H:%M"))
                else:
                    st.caption(str(rated_at))
            render_job_card(job, show_rating=False)
        st.divider()

    if len(jobs) < total:
        if st.button(f"Mostra altre {min(PAGE_SIZE, total - len(jobs))}", key="history_more"):
            st.session_state["history_limit"] = limit + PAGE_SIZE
            st.rerun()
