"""
Componente riutilizzabile: card di un annuncio.

Riga 1: titolo + badge "Top X%" (posizione tra gli annunci in attesa)
Riga 2: azienda · località · modalità
Riga 3: chip con le skill del profilo presenti nell'annuncio
Poi: punti chiave o testo evidenziato, link all'annuncio, voto.

Stili: classi `.junto-*` definite in ui/theme/css.py (solo variabili del tema).
Testi: ripuliti con ui.text.clean_text, poi escapati prima di andare nell'HTML.
"""
from datetime import date as date_type
import html
import re
from functools import lru_cache

import streamlit as st
from rapidfuzz import fuzz

from app_config import load_settings
from ui.text import clean_text

RATING_LEGEND = (
    "1 = non mi interessa · 2 = poco · 3 = nella media · "
    "4 = interessante · 5 = perfetto per me"
)


def top_badge_class(top_share_pct: float) -> str:
    """Classe CSS del badge in base alla posizione: più piccolo = migliore match."""
    if top_share_pct <= 10:
        return "junto-badge--top"
    if top_share_pct <= 30:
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

def _work_mode_label(job: dict) -> str:
    is_remote = job.get("is_remote")
    job_type = (job.get("job_type") or "").lower()
    if is_remote and "hybrid" in job_type:
        return "ibrido"
    if is_remote:
        return "remoto"
    return "in sede"


# ─── helper: frasi chiave evidenziate ────────────────────────────────────────

@lru_cache(maxsize=1)
def _sentence_match_threshold() -> float:
    """Soglia (0–100) per il match fuzzy delle frasi, da settings.yaml."""
    return load_settings().get("enrichment", {}).get("sentence_match_threshold", 85)


def _highlight_sentences(description: str, important: list[str]) -> str:
    """
    Trova le frasi chiave (estratte dall'LLM) dentro la descrizione originale con
    RapidFuzz e le evidenzia. Restituisce HTML sicuro (tutto escapato).
    """
    text = description or ""
    if not text or not important:
        return html.escape(text)

    segments = [s.strip() for s in re.split(r"(?<=[.!?])\s+", text) if s.strip()]
    threshold = _sentence_match_threshold()
    matched: set[int] = set()

    for imp in important:
        target = imp.strip()
        if not target:
            continue
        best_idx, best_score = -1, 0.0
        for i, seg in enumerate(segments):
            if i in matched:
                continue
            score = max(fuzz.ratio(target, seg), fuzz.partial_ratio(target, seg))
            if score > best_score:
                best_idx, best_score = i, score
        if best_idx >= 0 and best_score >= threshold:
            matched.add(best_idx)

    out = []
    for i, seg in enumerate(segments):
        safe = html.escape(seg)
        out.append(f'<mark class="junto-highlight">{safe}</mark>' if i in matched else safe)
    return " ".join(out)


def _show_description_text(text: str) -> None:
    """Testo grezzo dell'annuncio: niente markdown interpretato, a capo preservati."""
    st.markdown(
        f'<div style="white-space: pre-wrap">{html.escape(text)}</div>',
        unsafe_allow_html=True,
    )


# ─── card ─────────────────────────────────────────────────────────────────────

def render_job_card(job: dict, show_rating: bool = True, card_variant: str = "keypoints") -> None:
    """
    Renderizza la card di un annuncio.

    job : colonne della tabella `jobs` + opzionali `rating`, `was_bookmarked`,
          `top_share` (percentuale: 8 = "top 8%")
    show_rating : mostra voto e azioni
    card_variant : "keypoints" (punti chiave) oppure "highlighted" (testo con frasi evidenziate)
    """
    job_id = job["id"]
    title = html.escape(clean_text(job.get("title")) or "—")
    company = html.escape(clean_text(job.get("company")) or "Azienda sconosciuta")
    location = html.escape(clean_text(job.get("location")))
    job_type = job.get("job_type") or ""
    sal_min = job.get("salary_min")
    sal_max = job.get("salary_max")
    sal_cur = job.get("salary_currency") or "€"
    description = clean_text(job.get("description"))
    url = job.get("url") or ""
    date_posted = job.get("date_posted")
    source = job.get("source") or ""

    top_share = job.get("top_share")
    profile_skills = st.session_state.get("profile_skills", []) or []
    matched_skills = _extract_skills(job, profile_skills, k=3)

    with st.container(border=True):
        col_title, col_score = st.columns([5, 1])
        with col_title:
            st.markdown(f'<div class="junto-card-title">{title}</div>', unsafe_allow_html=True)
        with col_score:
            if top_share is not None:
                st.markdown(
                    f'<span class="junto-badge {top_badge_class(top_share)}">Top {max(top_share, 1):.0f}%</span>'
                    '<div class="junto-badge-caption">tra gli annunci in attesa</div>',
                    unsafe_allow_html=True,
                )
            else:
                st.markdown('<span class="junto-badge junto-badge--muted">—</span>',
                            unsafe_allow_html=True)

        mode = _work_mode_label(job)
        elems = [f"<strong>{company}</strong>"]
        if location:
            elems.append(location)
        elems.append(mode)
        st.markdown(f'<div class="junto-meta">{" · ".join(elems)}</div>', unsafe_allow_html=True)

        if matched_skills:
            chips = "".join(f'<span class="junto-chip">{html.escape(s)}</span>' for s in matched_skills)
            st.markdown(chips, unsafe_allow_html=True)

        col_a, col_b, col_c = st.columns(3)
        with col_a:
            if sal_min and sal_max:
                st.caption(f"💰 {int(sal_min)//1000}k–{int(sal_max)//1000}k {sal_cur}")
            elif sal_min:
                st.caption(f"💰 da {int(sal_min)//1000}k {sal_cur}")
            elif sal_max:
                st.caption(f"💰 fino a {int(sal_max)//1000}k {sal_cur}")
            else:
                st.caption("💰 Stipendio non indicato")
        with col_b:
            if job_type:
                st.caption(f"📋 {job_type.capitalize()}")
        with col_c:
            days_ago = "data non indicata"
            if date_posted:
                if isinstance(date_posted, str):
                    import pandas as pd
                    date_posted = pd.to_datetime(date_posted).date()
                delta = (date_type.today() - date_posted).days
                days_ago = f"{delta} giorno fa" if delta == 1 else f"{delta} giorni fa"
            st.caption(f"📅 {days_ago}" + (f" · {source.capitalize()}" if source else ""))

        st.divider()

        keypoints = job.get("enriched_keypoints") or []
        sentences = job.get("enriched_sentences") or []

        if card_variant == "keypoints" and keypoints:
            st.markdown('<div class="junto-section-title">Punti chiave</div>', unsafe_allow_html=True)
            items = "".join(f"<li>{html.escape(clean_text(k))}</li>" for k in keypoints)
            st.markdown(f'<ul class="junto-keypoints">{items}</ul>', unsafe_allow_html=True)
            # key legata all'annuncio: ogni nuova card parte con la sezione chiusa
            # stessa etichetta e stessa key del ramo senza punti chiave: se i punti arrivano
            # mentre la card è aperta, la sezione non si richiude
            with st.expander("Leggi la descrizione", expanded=False, key=f"desc_{job_id}"):
                _show_description_text(description or "Nessuna descrizione disponibile.")
        elif card_variant == "highlighted" and sentences:
            st.markdown('<div class="junto-section-title">Frasi chiave evidenziate</div>', unsafe_allow_html=True)
            st.markdown(_highlight_sentences(description, sentences), unsafe_allow_html=True)
        else:
            st.caption("Punti chiave non ancora disponibili per questo annuncio: vedi la descrizione.")
            with st.expander("Leggi la descrizione", expanded=False, key=f"desc_{job_id}"):
                _show_description_text(description or "Nessuna descrizione disponibile.")

        if url:
            st.link_button("🔗 Apri l'annuncio", url)

        if show_rating:
            cooldown = load_settings().get("digest", {}).get("skip_cooldown_days", 7)
            st.markdown("**Come lo valuti?**")
            st.caption(RATING_LEGEND)

            with st.expander("Aggiungi un motivo (opzionale)", expanded=False, key=f"reason_{job_id}"):
                st.text_input("👍 Mi piace perché…", key=f"like_reason_{job_id}")
                st.text_input("👎 Non mi piace perché…", key=f"dislike_reason_{job_id}")

            cols = st.columns(7)
            LABELS = {1: "😑 1", 2: "🤔 2", 3: "😶 3", 4: "👍 4", 5: "🔥 5"}
            for i, (rating, label) in enumerate(LABELS.items()):
                with cols[i]:
                    if st.button(label, key=f"rate_{job_id}_{rating}", use_container_width=True,
                                 help=RATING_LEGEND):
                        like_r = st.session_state.get(f"like_reason_{job_id}", "").strip()
                        dislike_r = st.session_state.get(f"dislike_reason_{job_id}", "").strip()
                        st.session_state["pending_rating"] = (job_id, rating, like_r, dislike_r)
                        st.rerun()

            with cols[5]:
                if st.button("⏭ Rimanda", key=f"skip_{job_id}", use_container_width=True,
                             help=f"Non lo valuti ora: ricompare nel digest dopo {cooldown} giorni."):
                    st.session_state["pending_skip"] = job_id
                    st.rerun()

            with cols[6]:
                if st.button("🔖 Salva", key=f"bookmark_{job_id}", use_container_width=True,
                             help="Lo salvi nella pagina Bookmarked per candidarti più tardi."):
                    st.session_state["pending_bookmark"] = job_id
                    st.rerun()
