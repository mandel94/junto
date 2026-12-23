"""
Componente riutilizzabile: card di un annuncio.

Riga 1: titolo + badge "X% affine" (corrispondenza assoluta al profilo, 0-100%)
Riga 2: azienda · località · modalità + fascia metadati (stipendio, contratto, data)
Riga 3: chip con le skill del profilo presenti nell'annuncio
Poi: punti chiave, descrizione espandibile, link all'annuncio, azioni di voto.

Stili: classi semantiche `.junto-*` definite nella visione attiva (`ui/themes/`).
Testi: ripuliti con ui.text.clean_text, poi escapati prima di andare nell'HTML.
"""
from datetime import date as date_type
import html

import streamlit as st

from app_config import load_settings
from ui.text import clean_text, format_description_html
from ui.widgets import svg_icon

RATING_LEGEND = (
    "1 = non mi interessa · 2 = poco · 3 = nella media · "
    "4 = interessante · 5 = perfetto per me"
)


def match_badge_class(match_pct: float) -> str:
    """Classe CSS del badge in base alla corrispondenza assoluta (0-100%): più alto = migliore match."""
    if match_pct >= 75:
        return "junto-badge--top"
    if match_pct >= 50:
        return "junto-badge--mid"
    return "junto-badge--muted"


# ─── helper: skill match (solo presentazione) ────────────────────────────────

def _extract_skills(job: dict, profile_skills: list[str], k: int = 3) -> list[str]:
    """
    Interseca le skill del profilo con le parole di title + description.
    Restituisce le prime `k` in ordine di comparsa. Nessun accesso a DB/ranking.
    Match su parole intere, skill di almeno 2 caratteri.
    """
    if not profile_skills:
        return []
    haystack = f"{clean_text(job.get('title'))} {clean_text(job.get('description'))}".lower()
    out: list[str] = []
    seen: set[str] = set()
    for raw in profile_skills:
        s = (raw or "").strip()
        if len(s) < 2 or s.lower() in seen:
            continue
        if f" {s.lower()} " in f" {haystack} ":
            out.append(s)
            seen.add(s.lower())
        if len(out) >= k:
            break
    return out


# ─── helper: modalità di lavoro ──────────────────────────────────────────────

_JOB_TYPE_LABELS = {
    "fulltime": "Tempo pieno",
    "parttime": "Part-time",
    "contract": "Contratto",
    "internship": "Stage",
}


def _work_mode_label(job: dict) -> str:
    is_remote = job.get("is_remote")
    job_type = (job.get("job_type") or "").lower()
    if is_remote and "hybrid" in job_type:
        return "Ibrido"
    if is_remote:
        return "Remoto"
    return "In sede"


def _show_description_text(text: str) -> None:
    """Renderizza la descrizione dell'annuncio in formato HTML standardizzato e sicuro."""
    rendered = format_description_html(text, already_clean=True)
    if not rendered:
        rendered = '<div class="junto-job-desc"><p>Nessuna descrizione disponibile.</p></div>'
    st.markdown(rendered, unsafe_allow_html=True)


# ─── card ─────────────────────────────────────────────────────────────────────

def render_job_card(job: dict, show_rating: bool = True) -> None:
    """
    Renderizza la card di un annuncio.

    job : colonne della tabella `jobs` + opzionali `rating`, `was_bookmarked`,
          `match_pct` (percentuale intera 0-100 di corrispondenza al profilo)
    show_rating : mostra voto e azioni
    """
    job_id = job["id"]
    title = html.escape(clean_text(job.get("title")) or "-")
    company = html.escape(clean_text(job.get("company")) or "Azienda sconosciuta")
    location = html.escape(clean_text(job.get("location")))
    job_type_raw = (job.get("job_type") or "").strip().lower()
    job_type = _JOB_TYPE_LABELS.get(job_type_raw, job.get("job_type") or "")
    sal_min = job.get("salary_min")
    sal_max = job.get("salary_max")
    sal_cur = job.get("salary_currency") or "€"
    description = clean_text(job.get("description"))
    url = job.get("url") or ""
    date_posted = job.get("date_posted")
    source = job.get("source") or ""

    match_pct = job.get("match_pct")
    profile_skills = st.session_state.get("profile_skills", []) or []
    matched_skills = _extract_skills(job, profile_skills, k=3)

    with st.container(border=True, key=f"ag_card_job_{job_id}"):
        col_title, col_score = st.columns([4.2, 1.3], vertical_alignment="center")
        with col_title:
            st.markdown(f'<div class="junto-card-title">{title}</div>', unsafe_allow_html=True)
        with col_score:
            if match_pct is not None:
                st.markdown(
                    '<div class="junto-badge-wrap">'
                    f'<span class="junto-badge {match_badge_class(match_pct)}">{match_pct:.0f}% affine</span>'
                    '<div class="junto-badge-caption">al tuo profilo</div>'
                    '</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown(
                    '<div class="junto-badge-wrap">'
                    '<span class="junto-badge junto-badge--muted">-</span>'
                    '</div>',
                    unsafe_allow_html=True,
                )

        mode = _work_mode_label(job)
        elems = [f"<strong>{company}</strong>"]
        if location:
            elems.append(location)
        elems.append(mode)

        if sal_min and sal_max:
            sal_label = f"{int(sal_min)//1000}k–{int(sal_max)//1000}k {sal_cur}"
        elif sal_min:
            sal_label = f"da {int(sal_min)//1000}k {sal_cur}"
        elif sal_max:
            sal_label = f"fino a {int(sal_max)//1000}k {sal_cur}"
        else:
            sal_label = "Stipendio non indicato"

        days_ago = "data non indicata"
        if date_posted:
            if isinstance(date_posted, str):
                import pandas as pd
                date_posted = pd.to_datetime(date_posted).date()
            delta = (date_type.today() - date_posted).days
            days_ago = f"{delta} giorno fa" if delta == 1 else f"{delta} giorni fa"
        date_source = days_ago + (f" · {source.capitalize()}" if source else "")

        meta_items = [
            f'<span class="junto-meta-item">{svg_icon("wallet", size=14)}<span>{html.escape(sal_label)}</span></span>'
        ]
        if job_type:
            meta_items.append(
                f'<span class="junto-meta-item">{svg_icon("clock", size=14)}'
                f'<span>{html.escape(job_type.capitalize())}</span></span>'
            )
        meta_items.append(
            f'<span class="junto-meta-item">{svg_icon("calendar", size=14)}'
            f'<span>{html.escape(date_source)}</span></span>'
        )

        chips_html = ""
        if matched_skills:
            chips = "".join(f'<span class="junto-chip">{html.escape(s)}</span>' for s in matched_skills)
            chips_html = f'<div style="margin-top:8px;">{chips}</div>'

        st.markdown(
            '<div>'
            f'<div class="junto-meta">{" · ".join(elems)}</div>'
            f'<div class="junto-meta-strip">{"".join(meta_items)}</div>'
            f'{chips_html}'
            '</div>',
            unsafe_allow_html=True,
        )

        st.divider()

        keypoints = job.get("enriched_keypoints") or []

        if keypoints:
            st.markdown('<div class="junto-section-title">Punti chiave</div>', unsafe_allow_html=True)
            items = "".join(f"<li>{html.escape(clean_text(k))}</li>" for k in keypoints)
            st.markdown(f'<ul class="junto-keypoints">{items}</ul>', unsafe_allow_html=True)
            # key legata all'annuncio: ogni nuova card parte con la sezione chiusa
            # stessa etichetta e stessa key del ramo senza punti chiave: se i punti arrivano
            # mentre la card è aperta, la sezione non si richiude
            with st.expander("Leggi la descrizione", expanded=False, key=f"desc_{job_id}"):
                _show_description_text(description or "Nessuna descrizione disponibile.")
        else:
            st.caption("Punti chiave non ancora disponibili per questo annuncio: vedi la descrizione.")
            with st.expander("Leggi la descrizione", expanded=False, key=f"desc_{job_id}"):
                _show_description_text(description or "Nessuna descrizione disponibile.")

        if url:
            st.link_button("Apri l'annuncio", url, icon=":material/open_in_new:")

        if show_rating:
            cooldown = load_settings().get("digest", {}).get("skip_cooldown_days", 7)
            st.markdown(
                '<div class="junto-rating-prompt">Dai un voto per istruire il modello:</div>',
                unsafe_allow_html=True,
            )
            st.caption(RATING_LEGEND)

            with st.expander("Aggiungi un motivo (opzionale)", expanded=False, key=f"reason_{job_id}"):
                st.text_input("Mi piace perché...", key=f"like_reason_{job_id}")
                st.text_input("Non mi piace perché...", key=f"dislike_reason_{job_id}")

            cols = st.columns([1, 1, 1, 1, 1, 1.4, 1.4])
            icons = {
                1: ":material/star_border:",
                2: ":material/star_border:",
                3: ":material/star_half:",
                4: ":material/star:",
                5: ":material/star:",
            }
            for i, rating in enumerate((1, 2, 3, 4, 5)):
                with cols[i]:
                    if st.button(
                        str(rating),
                        icon=icons[rating],
                        key=f"rate_{job_id}_{rating}",
                        width="stretch",
                        help=RATING_LEGEND,
                    ):
                        like_r = st.session_state.get(f"like_reason_{job_id}", "").strip()
                        dislike_r = st.session_state.get(f"dislike_reason_{job_id}", "").strip()
                        st.session_state["pending_rating"] = (job_id, rating, like_r, dislike_r)
                        st.rerun()

            with cols[5]:
                if st.button(
                    "Salva",
                    icon=":material/bookmark_border:",
                    key=f"bookmark_{job_id}",
                    width="stretch",
                    help="Lo salvi nella pagina Salvati per candidarti più tardi.",
                ):
                    st.session_state["pending_bookmark"] = job_id
                    st.rerun()

            with cols[6]:
                if st.button(
                    "Rimanda",
                    icon=":material/skip_next:",
                    key=f"skip_{job_id}",
                    width="stretch",
                    help=f"Non lo valuti ora: ricompare nel digest dopo {cooldown} giorni.",
                ):
                    st.session_state["pending_skip"] = job_id
                    st.rerun()
