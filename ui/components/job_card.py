"""
Componente riutilizzabile: card di un job (design system Junto).

Riga 1: titolo offer (bold, grande) + badge match % colorato
Riga 2: azienda · località · modalità (testo secondario)
Riga 3: pill per i primi 3 skill matchati (badge radius full)

La logica di gestione degli eventi (pending_rating / pending_skip /
pending_bookmark + st.rerun) è INVARIATA rispetto alla versione
precente: cambia solo lo strato di presentazione.
"""
from datetime import date as date_type
import html
import re
from functools import lru_cache

import streamlit as st
import streamlit_shadcn_ui as ui
from rapidfuzz import fuzz

# Alias `facade` richiesto dal design system riferimento.
facade = ui

from design_tokens import score_variant, TOKENS


# ─── helper: skill match (solo presentazione) ────────────────────────────────

def _extract_skills(job: dict, profile_skills: list[str], k: int = 3) -> list[str]:
    """
    Interseca le skill del profilo utente con le parole presenti in
    title + description del job.  Restituisce le prime `k` in ordine
    di comparsa.  Nessun accesso a DB / ranking: puro layer di vista.

    Nota: il matching è su token lower-case, parole intere, skill lunghe
    >=2 char per evitare match su preposizioni-like ("c", "r", ...).
    """
    if not profile_skills:
        return []
    haystack = (
        f"{(job.get('title') or '')} {(job.get('description') or '')}"
    ).lower()
    out: list[str] = []
    seen: set[str] = set()
    for raw in profile_skills:
        s = (raw or "").strip()
        if len(s) < 2 or s.lower() in seen:
            continue
        # match parola intera, case-insensitive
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


# ─── helper: match score in percentuale ──────────────────────────────────────

def _score_pct(job: dict) -> float | None:
    raw = job.get("match_score")
    if raw is None:
        return None
    try:
        v = float(raw)
    except (TypeError, ValueError):
        return None
    # Cosine similarity (Rocchio) ∈ [0,1] o score raw LightGBM:
    # portiamo in [0,100] clamping valori plausibili.
    if 0.0 <= v <= 1.0:
        return v * 100.0
    # se già in scala 0-100-ish clamp
    return max(0.0, min(100.0, v))


# ─── helper: Variante B (highlight) ───────────────────────────────────────────

@lru_cache(maxsize=1)
def _sentence_match_threshold() -> float:
    """Threshold (0-100) for fuzzy sentence matching, from settings.yaml."""
    import yaml
    from pathlib import Path

    cfg_path = Path(__file__).parent.parent.parent / "config" / "settings.yaml"
    with open(cfg_path, encoding="utf-8") as f:
        cfg = yaml.safe_load(f)
    return cfg.get("enrichment", {}).get("sentence_match_threshold", 85)


def _highlight_sentences(description: str, important: list[str]) -> str:
    """
    Locate the LLM-extracted important sentences inside the original
    description via RapidFuzz and return an HTML string with the best
    matches wrapped in <mark class="junto-highlight">.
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
        if i in matched:
            out.append(f'<mark class="junto-highlight">{safe}</mark>')
        else:
            out.append(safe)
    return " ".join(out)


# ─── card ─────────────────────────────────────────────────────────────────────

def render_job_card(job: dict, show_rating: bool = True, card_variant: str = "keypoints") -> None:
    """
    Renderizza la card di un job.

    Parameters
    ----------
    job : dict con le colonne della tabella `jobs` + opzionali
          `rating`, `was_bookmarked`, `match_score`
    show_rating : se True, mostra i pulsanti di rating Likert
    card_variant : "keypoints" (Variant A, bullet list) oppure
                   "highlighted" (Variant B, full text con frasi chiave evidenziate)
    """
    job_id = job["id"]
    title = job.get("title", "—")
    company = job.get("company") or "Azienda sconosciuta"
    location = job.get("location") or ""
    job_type = job.get("job_type") or ""
    sal_min = job.get("salary_min")
    sal_max = job.get("salary_max")
    sal_cur = job.get("salary_currency") or "€"
    description = job.get("description") or ""
    url = job.get("url") or ""
    date_posted = job.get("date_posted")
    source = job.get("source") or ""

    pct = _score_pct(job)
    profile_skills = st.session_state.get("profile_skills", []) or []
    matched_skills = _extract_skills(job, profile_skills, k=3)

    # ── container card (design system) ─────────────────────────────────────────
    with st.container():
        st.markdown('<div class="junto-card">', unsafe_allow_html=True)

        # Riga 1: titolo + badge match score
        col_title, col_score = st.columns([5, 1])
        with col_title:
            st.markdown(
                f'<div class="junto-card-title">{title}</div>',
                unsafe_allow_html=True,
            )
        with col_score:
            if pct is not None:
                variant = score_variant(pct)
                ui.badges(
                    badge_list=[(f"{pct:.0f}%", variant)],
                    key=f"score_{job_id}",
                )
            else:
                ui.badges(
                    badge_list=[("—", "muted")],
                    key=f"score_{job_id}",
                )

        # Riga 2: azienda · località · modalità
        mode = _work_mode_label(job)
        elems = [f"<strong>{company}</strong>"]
        if location:
            elems.append(location)
        elems.append(mode)
        st.markdown(
            f'<div class="junto-meta">{" · ".join(elems)}</div>',
            unsafe_allow_html=True,
        )

        # Riga 3: pill skill matchate (solo se disponibili)
        if matched_skills:
            pills = [(s, "outline") for s in matched_skills]
            ui.badges(badge_list=pills, key=f"skills_{job_id}")

        # blocco economico/descrittivo derivato dalla card originale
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

        # ── descrizione (Variant A: key points · Variant B: highlighted) ────────
        keypoints = job.get("enriched_keypoints") or []
        sentences = job.get("enriched_sentences") or []

        if card_variant == "keypoints" and keypoints:
            st.markdown(
                '<div class="junto-section-title">Punti chiave</div>',
                unsafe_allow_html=True,
            )
            items = "".join(f"<li>{html.escape(k)}</li>" for k in keypoints)
            st.markdown(f'<ul class="junto-keypoints">{items}</ul>', unsafe_allow_html=True)
            with st.expander("↕ Descrizione completa", expanded=False):
                st.write(description or "_Nessuna descrizione disponibile._")
        elif card_variant == "highlighted" and sentences:
            st.markdown(
                '<div class="junto-section-title">Frasi chiave evidenziate</div>',
                unsafe_allow_html=True,
            )
            st.markdown(
                _highlight_sentences(description, sentences),
                unsafe_allow_html=True,
            )
        else:
            # fallback: nessuna enrichment disponibile → descrizione grezza
            preview = (
                description[:600].rsplit(" ", 1)[0] + "…"
                if len(description) > 600
                else description
            )
            with st.expander("↕ Espandi descrizione", expanded=False):
                st.write(description or "_Nessuna descrizione disponibile._")
            if not st.session_state.get(f"expanded_{job_id}"):
                st.write(preview or "_Nessuna descrizione disponibile._")

        col_link, _ = st.columns([1, 4])
        with col_link:
            if url:
                st.link_button("🔗 Apri annuncio", url)

        # ── rating (INVARIATO nei session_state keys + st.rerun) ────────────────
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

        st.markdown("</div>", unsafe_allow_html=True)