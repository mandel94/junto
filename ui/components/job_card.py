"""
Componente riutilizzabile: card di un job.
Mostra titolo, azienda, location, stipendio, descrizione breve
e i pulsanti di rating + azioni.
"""
from datetime import date as date_type

import streamlit as st


def render_job_card(job: dict, show_rating: bool = True) -> None:
    """
    Renderizza la card di un job.

    Parameters
    ----------
    job : dict con le colonne della tabella `jobs` + opzionali `rating` e `was_bookmarked`
    show_rating : se True, mostra i pulsanti di rating Likert
    """
    job_id = job["id"]
    title = job.get("title", "—")
    company = job.get("company") or "Azienda sconosciuta"
    location = job.get("location") or ""
    is_remote = job.get("is_remote")
    job_type = job.get("job_type") or ""
    sal_min = job.get("salary_min")
    sal_max = job.get("salary_max")
    sal_cur = job.get("salary_currency") or "€"
    description = job.get("description") or ""
    url = job.get("url") or ""
    date_posted = job.get("date_posted")
    source = job.get("source") or ""

    # ── header ────────────────────────────────────────────────────────────────
    st.subheader(title)

    # meta-line
    location_str = location
    if is_remote:
        location_str = f"{location_str} (remoto)" if location_str else "Remoto"
    meta = f"**{company}**"
    if location_str:
        meta += f" · {location_str}"
    st.markdown(meta)

    col_a, col_b, col_c = st.columns(3)
    with col_a:
        if sal_min and sal_max:
            st.caption(f"💰 {int(sal_min)//1000}k–{int(sal_max)//1000}k {sal_cur}")
        elif sal_min:
            st.caption(f"💰 da {int(sal_min)//1000}k {sal_cur}")
        elif sal_max:
            st.caption(f"💰 fino a {int(sal_max)//1000}k {sal_cur}")
        else:
            st.caption("💰 N/D")
    with col_b:
        if job_type:
            st.caption(f"📋 {job_type.capitalize()}")
    with col_c:
        days_ago = ""
        if date_posted:
            if isinstance(date_posted, str):
                import pandas as pd
                date_posted = pd.to_datetime(date_posted).date()
            delta = (date_type.today() - date_posted).days
            days_ago = f"{delta} giorno fa" if delta == 1 else f"{delta} giorni fa"
        st.caption(f"📅 {days_ago} · {source.capitalize()}")

    st.divider()

    # ── descrizione ───────────────────────────────────────────────────────────
    preview = description[:600].rsplit(" ", 1)[0] + "…" if len(description) > 600 else description
    with st.expander("↕ Espandi descrizione", expanded=False):
        st.write(description or "_Nessuna descrizione disponibile._")
    if not st.session_state.get(f"expanded_{job_id}"):
        st.write(preview or "_Nessuna descrizione disponibile._")

    col_link, _ = st.columns([1, 4])
    with col_link:
        if url:
            st.link_button("🔗 Apri annuncio", url)

    # ── rating ────────────────────────────────────────────────────────────────
    if show_rating:
        st.markdown("─── **Come valuti?** ───")
        cols = st.columns(7)

        LABELS = {1: "😑 1", 2: "🤔 2", 3: "😶 3", 4: "👍 4", 5: "🔥 5"}
        for i, (rating, label) in enumerate(LABELS.items()):
            with cols[i]:
                if st.button(label, key=f"rate_{job_id}_{rating}", use_container_width=True):
                    st.session_state["pending_rating"] = (job_id, rating)
                    st.rerun()

        with cols[5]:
            if st.button("⏭ Rimanda", key=f"skip_{job_id}", use_container_width=True):
                st.session_state["pending_skip"] = job_id
                st.rerun()

        with cols[6]:
            if st.button("🔖 Salva", key=f"bookmark_{job_id}", use_container_width=True):
                st.session_state["pending_bookmark"] = job_id
                st.rerun()
