"""
Pagina Profilo: visualizza il profile_text, le skill come tag,
e offre il bottone per re-eseguire l'onboarding.
"""
import html
import sys
from pathlib import Path

import streamlit as st

_ROOT = Path(__file__).parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from db.connection import get_connection
from db.profiles import has_model_checkpoint, set_model_phase
from demo.mode import is_demo_mode
from demo.store import get_demo_store
from ui.widgets import render_kpi_card, render_page_header


def _load_profile(profile_id: int) -> dict | None:
    if is_demo_mode():
        rec = get_demo_store().get_profile_record(profile_id)
        if not rec:
            return None
        return {
            "id": rec["id"],
            "onboarding_answers": rec["onboarding_answers"],
            "profile_text": rec["profile_text"],
            "model_phase": rec["model_phase"],
            "created_at": rec["created_at"],
            "updated_at": rec["updated_at"],
            "name": rec["name"],
        }
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, onboarding_answers, profile_text, model_phase, created_at, updated_at, name
            FROM user_profile WHERE id = %s
            """,
            (profile_id,),
        )
        row = cur.fetchone()
    conn.close()
    if not row:
        return None
    return {
        "id": row[0],
        "onboarding_answers": row[1],
        "profile_text": row[2],
        "model_phase": row[3],
        "created_at": row[4],
        "updated_at": row[5],
        "name": row[6],
    }


def _feedback_count(profile_id: int) -> int:
    if is_demo_mode():
        return get_demo_store().count_ratings(profile_id)
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM feedback WHERE profile_id = %s AND rating IS NOT NULL", (profile_id,))
        count = cur.fetchone()[0]
    conn.close()
    return int(count)


MODEL_OPTIONS = {"rocchio": "Base", "lgbm": "Personalizzato"}


def _on_model_change(profile_id: int, key: str) -> None:
    choice = st.session_state[key]
    if choice == "lgbm" and not has_model_checkpoint(profile_id):
        # Il modello personalizzato va prima addestrato (pagina Statistiche): intanto resta il base
        st.session_state[key] = "rocchio"
        st.toast("Il modello personalizzato non è ancora addestrato: resta attivo il base.")
        return
    set_model_phase(profile_id, choice)


def _model_selector(profile_id: int, phase: str) -> None:
    key = f"model_choice_{profile_id}"
    st.radio(
        "Modello di selezione",
        options=list(MODEL_OPTIONS),
        format_func=MODEL_OPTIONS.get,
        index=list(MODEL_OPTIONS).index(phase) if phase in MODEL_OPTIONS else 0,
        horizontal=True,
        key=key,
        on_change=_on_model_change,
        args=(profile_id, key),
    )
    st.caption(
        "Il base confronta gli annunci con il tuo profilo. Quello personalizzato impara dai tuoi voti "
        "e va addestrato dalla pagina Statistiche."
    )


def run() -> None:
    from db.profiles import get_active_profile, delete_profile, clear_active_profile
    active = get_active_profile()
    if active is None:
        st.warning("Nessun profilo selezionato.")
        return

    render_page_header(active.name, icon="user")

    profile = _load_profile(active.id)
    if not profile:
        st.warning("Profilo non trovato.")
        return

    answers: dict = profile["onboarding_answers"] or {}

    # ── modello di selezione scelto dall'utente ────────────────────────────────
    phase = profile["model_phase"]
    fb_count = _feedback_count(active.id)
    col_phase, col_fb = st.columns([2, 1])
    with col_phase:
        with st.container(border=True, key="ag_card_profile_model"):
            _model_selector(active.id, phase)
    with col_fb:
        render_kpi_card("Valutazioni totali", fb_count, icon="list")

    st.divider()

    # ── profilo testuale ───────────────────────────────────────────────────────
    st.subheader("Sintesi del profilo")
    st.caption("Si aggiorna automaticamente man mano che valuti gli annunci, oppure quando modifichi i dati in Impostazioni.")
    if is_demo_mode():
        from demo.ui import render_demo_synthesis_notice
        render_demo_synthesis_notice()
    st.write(profile["profile_text"] or "_Nessuna sintesi disponibile._")

    # ── dettagli onboarding ────────────────────────────────────────────────────
    st.divider()
    st.subheader("Dettagli")

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown(f"**Ruolo:** {answers.get('current_role', '-')}")
        st.markdown(f"**Esperienza:** {answers.get('experience_years', '-')}")
        st.markdown(f"**Livello cercato:** {answers.get('seniority_target', '-')}")
        st.markdown(f"**Modalità:** {answers.get('work_mode', '-')}")
        st.markdown(f"**Città o area:** {answers.get('location', '-')}")
    with col_b:
        sal_min = answers.get("salary_min") or 0
        sal_max = answers.get("salary_max") or 0
        if sal_min or sal_max:
            st.markdown(f"**Stipendio:** {int(sal_min)//1000}k–{int(sal_max)//1000}k €")
        st.markdown(f"**Settori:** {', '.join(answers.get('industries', [])) or '-'}")
        st.markdown(f"**Dimensione azienda:** {', '.join(answers.get('company_size', [])) or '-'}")
        st.markdown(f"**Disponibile a trasferirsi:** {answers.get('relocation', '-')}")

    from ranking.filters import summarize
    active_filters = summarize(active.digest_filters)
    st.markdown("**Filtri del digest:** " + (" · ".join(active_filters) if active_filters else "nessuno")
                + ". Si modificano dalla pagina Impostazioni.")

    # ── competenze come tag ────────────────────────────────────────────────────
    skills_raw = answers.get("skills", "")
    if skills_raw:
        st.divider()
        st.subheader("Competenze tecniche")
        skills = [s.strip() for s in skills_raw.split(",") if s.strip()]
        # Streamlit non ha un componente tag nativo - usiamo badge HTML
        badges = " ".join(f'<span class="junto-chip">{html.escape(s)}</span>' for s in skills)
        st.markdown(badges, unsafe_allow_html=True)

    # ── deal-breaker ───────────────────────────────────────────────────────────
    excluded_roles = answers.get("excluded_roles", "")
    excluded_sectors = answers.get("excluded_sectors", [])
    if excluded_roles or excluded_sectors:
        st.divider()
        st.subheader("Filtri negativi")
        if excluded_roles:
            st.markdown(f"**Ruoli esclusi:** {excluded_roles}")
        if excluded_sectors:
            st.markdown(f"**Settori esclusi:** {', '.join(excluded_sectors)}")

    # ── metadati ──────────────────────────────────────────────────────────────
    st.divider()
    st.caption(
        f"Profilo creato il {_fmt_date(profile['created_at'])} · "
        f"Aggiornato il {_fmt_date(profile['updated_at'])}"
    )

    # ── reset onboarding ──────────────────────────────────────────────────────
    st.divider()
    st.subheader("Elimina questo profilo")
    st.markdown(
        "Cancella questo profilo con le sue valutazioni, sessioni e modelli. "
        "Gli altri profili non vengono toccati. **Non si può annullare.**"
    )
    confirmed = st.checkbox(f"Ho capito: elimina il profilo «{active.name}»", key="delete_profile_confirm")
    if st.button("Elimina profilo", icon=":material/delete_outline:", type="secondary", disabled=not confirmed):
        delete_profile(active.id)
        clear_active_profile()
        st.rerun()


def _fmt_date(val) -> str:
    if val is None:
        return "-"
    if hasattr(val, "strftime"):
        return val.strftime("%d/%m/%Y")
    return str(val)[:10]
