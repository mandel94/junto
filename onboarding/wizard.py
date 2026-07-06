"""
Wizard di onboarding multi-step in Streamlit.
Raccoglie le risposte in 4 blocchi, poi usa l'LLM locale per generare
un profile_text narrativo e lo salva con il suo embedding in user_profile.
"""
import json
import logging
from pathlib import Path
import time

import ollama
import streamlit as st
import yaml

from db.connection import get_connection
from db.logging_config import initialize_logging

# Initialize logging for onboarding module
initialize_logging()
logger = logging.getLogger(__name__)

STEPS = [
    "A — Identità professionale",
    "B — Competenze",
    "C — Preferenze lavorative",
    "D — Filtri negativi",
    "Riepilogo",
]

INDUSTRIES = [
    "Tech / Software", "Finance / Banking", "Healthcare / Pharma",
    "Retail / E-commerce", "Manufacturing / Industry", "Media / Publishing",
    "Consulting", "Education", "Telecomunicazioni", "Automotive",
    "Energy / Utilities", "Altro",
]

EXCLUDED_SECTORS = [
    "Finance / Banking", "Gambling / Betting", "Tobacco", "Defense / Arms",
    "Oil & Gas", "Altro",
]


def run() -> None:
    st.title("Benvenuto in Junto 👋")
    st.markdown("Rispondi a queste domande una volta sola — il tuo profilo verrà usato per personalizzare il ranking dei job.")
    logger.info("Onboarding wizard started")

    if "ob_step" not in st.session_state:
        st.session_state.ob_step = 0
    if "ob_answers" not in st.session_state:
        st.session_state.ob_answers = {}

    step = st.session_state.ob_step
    st.progress((step) / (len(STEPS) - 1), text=f"Passo {step + 1} di {len(STEPS)}: {STEPS[step]}")
    st.divider()

    if step == 0:
        _step_a()
    elif step == 1:
        _step_b()
    elif step == 2:
        _step_c()
    elif step == 3:
        _step_d()
    elif step == 4:
        _step_summary()


# ─── blocchi ──────────────────────────────────────────────────────────────────

def _step_a() -> None:
    a = st.session_state.ob_answers
    st.header("A — Identità professionale")

    a["current_role"] = st.text_input(
        "Qual è il tuo ruolo attuale o più recente?",
        value=a.get("current_role", ""),
        placeholder="es. Backend Engineer, Data Analyst…",
    )
    a["experience_years"] = st.selectbox(
        "Quanti anni di esperienza hai in totale?",
        ["0–1", "2–5", "6–10", "10+"],
        index=["0–1", "2–5", "6–10", "10+"].index(a.get("experience_years", "2–5")),
    )
    a["industries"] = st.multiselect(
        "In quale settore/industria hai lavorato principalmente?",
        INDUSTRIES,
        default=a.get("industries", []),
    )
    a["industries_other"] = st.text_input(
        "Altro settore (specifica, opzionale)",
        value=a.get("industries_other", ""),
    )
    a["seniority_target"] = st.selectbox(
        "Qual è il tuo livello di seniority target?",
        ["junior", "mid", "senior", "lead", "exec"],
        index=["junior", "mid", "senior", "lead", "exec"].index(a.get("seniority_target", "mid")),
    )

    if st.button("Avanti →", key="next_a"):
        if not a.get("current_role", "").strip():
            st.error("Inserisci almeno il tuo ruolo attuale.")
        else:
            st.session_state.ob_step += 1
            st.rerun()


def _step_b() -> None:
    a = st.session_state.ob_answers
    st.header("B — Competenze")

    a["skills"] = st.text_input(
        "Elenca le tue 5 competenze tecniche principali (separate da virgola)",
        value=a.get("skills", ""),
        placeholder="es. Python, SQL, AWS, React, Docker",
    )
    a["soft_skills"] = st.text_area(
        "Competenze trasversali che vuoi valorizzare (opzionale)",
        value=a.get("soft_skills", ""),
        placeholder="es. leadership, comunicazione, problem solving",
    )
    a["skills_to_learn"] = st.text_input(
        "Tecnologie/strumenti che vuoi imparare (opzionale)",
        value=a.get("skills_to_learn", ""),
        placeholder="es. Rust, Kubernetes, LLM fine-tuning",
    )

    col1, col2 = st.columns(2)
    with col1:
        if st.button("← Indietro", key="back_b"):
            st.session_state.ob_step -= 1
            st.rerun()
    with col2:
        if st.button("Avanti →", key="next_b"):
            if not a.get("skills", "").strip():
                st.error("Inserisci almeno una competenza tecnica.")
            else:
                st.session_state.ob_step += 1
                st.rerun()


def _step_c() -> None:
    a = st.session_state.ob_answers
    st.header("C — Preferenze lavorative")

    a["work_mode"] = st.selectbox(
        "Modalità di lavoro preferita",
        ["remoto", "ibrido", "in presenza"],
        index=["remoto", "ibrido", "in presenza"].index(a.get("work_mode", "ibrido")),
    )
    a["location"] = st.text_input(
        "Città/area geografica accettabile",
        value=a.get("location", ""),
        placeholder="es. Milano, Roma, tutta Italia",
    )
    a["relocation"] = st.selectbox(
        "Disponibile a trasferte o relocation?",
        ["no", "occasionali", "sì"],
        index=["no", "occasionali", "sì"].index(a.get("relocation", "no")),
    )

    st.markdown("**Range salariale atteso (€/anno, opzionale)**")
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        a["salary_min"] = st.number_input(
            "Minimo", min_value=0, value=int(a.get("salary_min") or 0), step=5_000
        )
    with col_s2:
        a["salary_max"] = st.number_input(
            "Massimo", min_value=0, value=int(a.get("salary_max") or 0), step=5_000
        )

    a["company_size"] = st.multiselect(
        "Dimensione aziendale preferita",
        ["startup", "PMI", "corporate", "qualsiasi"],
        default=a.get("company_size", ["qualsiasi"]),
    )

    col1, col2 = st.columns(2)
    with col1:
        if st.button("← Indietro", key="back_c"):
            st.session_state.ob_step -= 1
            st.rerun()
    with col2:
        if st.button("Avanti →", key="next_c"):
            st.session_state.ob_step += 1
            st.rerun()


def _step_d() -> None:
    a = st.session_state.ob_answers
    st.header("D — Filtri negativi (deal-breaker)")

    a["excluded_roles"] = st.text_area(
        "Ruoli/titoli che NON vuoi vedere",
        value=a.get("excluded_roles", ""),
        placeholder="es. Sales Manager, Support Agent",
    )
    a["excluded_sectors"] = st.multiselect(
        "Settori che vuoi escludere",
        EXCLUDED_SECTORS,
        default=a.get("excluded_sectors", []),
    )
    a["other_exclusions"] = st.text_area(
        "Altro da tenere fuori (opzionale)",
        value=a.get("other_exclusions", ""),
    )

    col1, col2 = st.columns(2)
    with col1:
        if st.button("← Indietro", key="back_d"):
            st.session_state.ob_step -= 1
            st.rerun()
    with col2:
        if st.button("Completa onboarding →", key="next_d"):
            st.session_state.ob_step += 1
            st.rerun()


def _step_summary() -> None:
    a = st.session_state.ob_answers
    st.header("Riepilogo")
    # TODO Il riepilogo deve in un formato leggibile da un una persona che non conosce JSON. 
    st.json(a)

    col1, col2 = st.columns(2)
    with col1:
        if st.button("← Modifica", key="back_summary"):
            st.session_state.ob_step -= 1
            st.rerun()
    with col2:
        if st.button("Salva profilo e inizia", type="primary", key="save_profile"):
            logger.info("Profile save started by user")
            from ingestion.embedder import embed_single
            with st.spinner("Genero il tuo profilo con l'AI locale…"):
                profile_text = _synthesize_profile(a)
            with st.spinner("Calcolo l'embedding del profilo…"):
                emb = embed_single(f"query: {profile_text}")
            _save_to_db(a, profile_text, emb)
            logger.info("Profile saved successfully")
            st.success("Profilo salvato! Vai a **Daily Digest** per iniziare.")
            # reset onboarding state
            st.session_state.pop("ob_step", None)
            st.session_state.pop("ob_answers", None)
            st.rerun()


# ─── helpers ──────────────────────────────────────────────────────────────────

def _synthesize_profile(answers: dict) -> str:
    cfg_path = Path(__file__).parent.parent / "config" / "settings.yaml"
    with open(cfg_path) as f:
        cfg = yaml.safe_load(f)
    model = cfg.get("ollama", {}).get("model", "qwen2.5")
    base_url = cfg.get("ollama", {}).get("base_url", "http://localhost:11434")

    logger.debug("Synthesizing profile with LLM: %s", model)
    
    prompt = (
        "Sei un esperto di recruitment. "
        "Sintetizza queste risposte di onboarding in un paragrafo descrittivo "
        "che catturi l'identità professionale, le competenze chiave, le preferenze "
        "e i vincoli dell'utente. Scrivi in terza persona, tono neutro, 200 parole max.\n\n"
        f"RISPOSTE: {json.dumps(answers, ensure_ascii=False)}"
    )

    try:
        client = ollama.Client(host=base_url)
        response = client.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}],
        )
        result = response["message"]["content"].strip()
        logger.debug("Profile synthesized successfully (%d chars)", len(result))
        return result
    except Exception as exc:
        logger.warning("LLM not available (%s). Using fallback text.", exc)
        return (
            f"Professionista con ruolo {answers.get('current_role', 'N/A')} "
            f"e {answers.get('experience_years', 'N/A')} anni di esperienza. "
            f"Competenze principali: {answers.get('skills', 'N/A')}. "
            f"Preferisce lavoro {answers.get('work_mode', 'ibrido')} "
            f"a {answers.get('location', 'Italia')}."
        )


def _save_to_db(answers: dict, profile_text: str, embedding) -> None:
    logger.debug("Saving profile to database")
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            cur.execute("DELETE FROM user_profile")  # single-user
            cur.execute(
                """
                INSERT INTO user_profile (onboarding_answers, profile_text, profile_embedding, model_phase)
                VALUES (%s, %s, %s, 'rocchio')
                """,
                (json.dumps(answers, ensure_ascii=False), profile_text, embedding.tolist()),
            )
        conn.commit()
        logger.info("User profile saved successfully")
    except Exception as exc:
        logger.error("Failed to save profile to database", exc_info=True)
        raise
    finally:
        conn.close()
