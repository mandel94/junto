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
from ui.components.job_card import render_job_card


def _load_history(rating_filter: list[int] | None, source_filter: str) -> list[dict]:
    conn = get_connection()
    with conn.cursor() as cur:
        conditions = ["f.rating IS NOT NULL"]
        params: list = []

        if rating_filter:
            conditions.append("f.rating = ANY(%s)")
            params.append(rating_filter)

        if source_filter and source_filter != "Tutte":
            conditions.append("j.source = %s")
            params.append(source_filter.lower())

        where = " AND ".join(conditions)
        cur.execute(
            f"""
            SELECT j.id, j.title, j.company, j.location, j.is_remote, j.job_type,
                   j.salary_min, j.salary_max, j.salary_currency, j.description,
                   j.url, j.date_posted, j.source,
                   f.rating, f.was_bookmarked, f.was_applied, f.rated_at
            FROM feedback f
            JOIN jobs j ON j.id = f.job_id
            WHERE {where}
            ORDER BY f.rated_at DESC
            """,
            params or None,
        )
        cols = [d[0] for d in cur.description]
        rows = [dict(zip(cols, r)) for r in cur.fetchall()]
    conn.close()
    return rows


def run() -> None:
    st.title("📚 Storico valutazioni")

    col1, col2, col3 = st.columns(3)
    with col1:
        rating_filter = st.multiselect(
            "Filtra per rating",
            [1, 2, 3, 4, 5],
            default=[],
            format_func=lambda r: {1: "😑 1", 2: "🤔 2", 3: "😶 3", 4: "👍 4", 5: "🔥 5"}[r],
        )
    with col2:
        source_filter = st.selectbox(
            "Fonte",
            ["Tutte", "LinkedIn", "Indeed", "Glassdoor", "Google"],
        )

    jobs = _load_history(rating_filter or None, source_filter)

    st.caption(f"{len(jobs)} job trovati")
    st.divider()

    if not jobs:
        st.info("Nessun risultato per i filtri selezionati.")
        return

    RATING_EMOJI = {1: "😑", 2: "🤔", 3: "😶", 4: "👍", 5: "🔥"}

    for job in jobs:
        rating = job.get("rating")
        col_r, col_c = st.columns([1, 8])
        with col_r:
            if rating:
                st.markdown(f"## {RATING_EMOJI.get(rating, '')} {rating}")
        with col_c:
            rated_at = job.get("rated_at")
            if rated_at:
                if hasattr(rated_at, "strftime"):
                    st.caption(rated_at.strftime("%d/%m/%Y %H:%M"))
                else:
                    st.caption(str(rated_at))
            render_job_card(job, show_rating=False)
        st.divider()
