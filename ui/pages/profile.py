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


def _load_profile() -> dict | None:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute(
            """
            SELECT id, onboarding_answers, profile_text, model_phase, created_at, updated_at
            FROM user_profile LIMIT 1
            """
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
    }


def _feedback_count() -> int:
    conn = get_connection()
    with conn.cursor() as cur:
        cur.execute("SELECT COUNT(*) FROM feedback WHERE rating IS NOT NULL")
        count = cur.fetchone()[0]
    conn.close()
    return int(count)


def run() -> None:
    st.title("👤 Il tuo profilo")

    profile = _load_profile()
    if not profile:
        st.warning("Nessun profilo trovato.")
        return

    answers: dict = profile["onboarding_answers"] or {}

    # ── badge stato modello ────────────────────────────────────────────────────
    phase = profile["model_phase"]
    fb_count = _feedback_count()
    col_phase, col_fb = st.columns(2)
    with col_phase:
        if phase == "lgbm":
            st.success(f"🤖 Modello attivo: **LightGBM**")
        else:
            st.info(f"📐 Modello attivo: **Rocchio** (serve almeno 30 feedback)")
    with col_fb:
        st.metric("Feedback totali", fb_count, delta=None)

    st.divider()

    # ── profilo testuale ───────────────────────────────────────────────────────
    st.subheader("Sintesi del profilo")
    st.write(profile["profile_text"] or "_Nessuna sintesi disponibile._")

    # ── dettagli onboarding ────────────────────────────────────────────────────
    st.divider()
    st.subheader("Dettagli")

    col_a, col_b = st.columns(2)
    with col_a:
        st.markdown(f"**Ruolo:** {answers.get('current_role', '—')}")
        st.markdown(f"**Esperienza:** {answers.get('experience_years', '—')}")
        st.markdown(f"**Seniority target:** {answers.get('seniority_target', '—')}")
        st.markdown(f"**Modalità:** {answers.get('work_mode', '—')}")
        st.markdown(f"**Location:** {answers.get('location', '—')}")
    with col_b:
        sal_min = answers.get("salary_min") or 0
        sal_max = answers.get("salary_max") or 0
        if sal_min or sal_max:
            st.markdown(f"**Stipendio:** {int(sal_min)//1000}k–{int(sal_max)//1000}k €")
        st.markdown(f"**Settori:** {', '.join(answers.get('industries', [])) or '—'}")
        st.markdown(f"**Dim. aziendale:** {', '.join(answers.get('company_size', [])) or '—'}")
        st.markdown(f"**Relocation:** {answers.get('relocation', '—')}")

    # ── competenze come tag ────────────────────────────────────────────────────
    skills_raw = answers.get("skills", "")
    if skills_raw:
        st.divider()
        st.subheader("Competenze tecniche")
        skills = [s.strip() for s in skills_raw.split(",") if s.strip()]
        # Streamlit non ha un componente tag nativo — usiamo badge HTML
        badges = " ".join(
            f'<span style="background:#1e3a5f;color:#e0e8f0;padding:2px 10px;'
            f'border-radius:12px;margin:2px;font-size:0.85em">{html.escape(s)}</span>'
            for s in skills
        )
        st.markdown(badges, unsafe_allow_html=True)

    # ── deal-breaker ───────────────────────────────────────────────────────────
    excluded_roles = answers.get("excluded_roles", "")
    excluded_sectors = answers.get("excluded_sectors", [])
    if excluded_roles or excluded_sectors:
        st.divider()
        st.subheader("🚫 Filtri negativi")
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
    st.subheader("Rifare l'onboarding")
    st.markdown(
        "Questo cancella il profilo attuale (risposte, sintesi e vettore). "
        "Le valutazioni già date restano nello storico, ma il ranking ripartirà dal nuovo profilo. "
        "**Non si può annullare.**"
    )
    confirmed = st.checkbox("Ho capito, voglio cancellare il profilo attuale", key="reset_profile_confirm")
    if st.button("🔄 Cancella profilo e rifai l'onboarding", type="secondary", disabled=not confirmed):
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("DELETE FROM user_profile")
        conn.commit()
        conn.close()
        # Pulisce il digest in sessione per forzare ricalcolo
        for key in ["digest_ids", "digest_index", "digest_session_id", "prefetch_buffer", "last_action"]:
            st.session_state.pop(key, None)
        st.session_state.pop("reset_profile_confirm", None)
        st.rerun()


def _fmt_date(val) -> str:
    if val is None:
        return "—"
    if hasattr(val, "strftime"):
        return val.strftime("%d/%m/%Y")
    return str(val)[:10]
