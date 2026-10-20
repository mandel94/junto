"""
Wizard di onboarding multi-step in Streamlit.
Raccoglie le risposte in 4 blocchi, poi usa l'LLM locale per generare
un profile_text narrativo e lo salva con il suo embedding in user_profile.
"""
import json
import logging
import streamlit as st

from db.connection import get_connection
from ollama_client import get_ollama_client, get_ollama_model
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

    # Se ci sono già profili, l'utente può tornare alla selezione senza crearne uno nuovo
    from db.profiles import list_profiles
    if list_profiles():
        if st.button("← Torna alla selezione profilo", key="back_to_gate"):
            st.session_state.pop("creating_profile", None)
            st.session_state.pop("ob_step", None)
            st.session_state.pop("ob_answers", None)
            st.rerun()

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

    a["profile_name"] = st.text_input(
        "Come vuoi chiamare questo profilo?",
        value=a.get("profile_name", ""),
        placeholder="es. Ricerca 2026, Lavoro estate, Plan B",
        help="Il nome compare nella schermata di selezione profilo.",
    )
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
            if a["salary_min"] and a["salary_max"] and a["salary_min"] > a["salary_max"]:
                st.error("Il minimo non può essere superiore al massimo. Correggi il range salariale.")
            else:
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


SUMMARY_LABELS = [
    ("Ruolo attuale", "current_role"),
    ("Anni di esperienza", "experience_years"),
    ("Settori", "industries"),
    ("Altro settore", "industries_other"),
    ("Seniority target", "seniority_target"),
    ("Competenze tecniche", "skills"),
    ("Competenze trasversali", "soft_skills"),
    ("Da imparare", "skills_to_learn"),
    ("Modalità di lavoro", "work_mode"),
    ("Città / area", "location"),
    ("Trasferte / relocation", "relocation"),
    ("Stipendio minimo (€/anno)", "salary_min"),
    ("Stipendio massimo (€/anno)", "salary_max"),
    ("Dimensione aziendale", "company_size"),
    ("Ruoli da escludere", "excluded_roles"),
    ("Settori esclusi", "excluded_sectors"),
    ("Altre esclusioni", "other_exclusions"),
]


def _summary_value(value) -> str:
    if isinstance(value, list):
        return ", ".join(str(v) for v in value) if value else "—"
    if isinstance(value, (int, float)):
        return f"{int(value):,}".replace(",", ".") if value else "non indicato"
    return str(value).strip() if value not in (None, "") else "—"


def _step_summary() -> None:
    a = st.session_state.ob_answers
    st.header("Riepilogo")
    st.markdown("Controlla le tue risposte. Se qualcosa non va, torna indietro e modificalo.")

    for label, key in SUMMARY_LABELS:
        st.markdown(f"**{label}:** {_summary_value(a.get(key))}")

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
                profile_text, generated_by_llm = _synthesize_profile(a)
            with st.spinner("Calcolo l'embedding del profilo…"):
                emb = embed_single(f"query: {profile_text}")
            from db.profiles import create_profile, set_active_profile
            from db.profiles import list_profiles
            name = a.pop("profile_name", "") or f"Profilo {len(list_profiles()) + 1}"
            new_id = create_profile(name, a, profile_text, emb)
            set_active_profile(new_id)
            st.session_state.pop("creating_profile", None)
            logger.info("Profile saved successfully")
            # reset onboarding state
            st.session_state.pop("ob_step", None)
            st.session_state.pop("ob_answers", None)
            if generated_by_llm:
                st.success("Profilo salvato!")
            else:
                st.warning(
                    "Profilo salvato, ma la sintesi automatica non è stata generata perché Ollama "
                    "non risponde: è stato usato un testo semplificato. Puoi rifare l'onboarding "
                    "dalla pagina Profilo quando Ollama è attivo."
                )
            # Nessun st.rerun qui: cancellerebbe il messaggio. Il pulsante sotto ricarica l'app.
            if st.button("Apri il Daily Digest →", type="primary", key="open_digest"):
                st.rerun()


# ─── helpers ──────────────────────────────────────────────────────────────────

def _synthesize_profile(answers: dict) -> tuple[str, bool]:
    """
    Restituisce (testo, generato_dall_llm). Se Ollama non risponde usa un testo
    semplificato e lo segnala, così la UI può avvisare l'utente.
    """
    model = get_ollama_model()

    logger.debug("Synthesizing profile with LLM: %s", model)
    
    prompt = (
        "Sei un esperto di recruitment. "
        "Sintetizza queste risposte di onboarding in un paragrafo descrittivo "
        "che catturi l'identità professionale, le competenze chiave, le preferenze "
        "e i vincoli dell'utente. Scrivi in terza persona, tono neutro, 200 parole max.\n\n"
        f"RISPOSTE: {json.dumps(answers, ensure_ascii=False)}"
    )

    try:
        client = get_ollama_client()
        response = client.chat(
            model=model,
            messages=[{"role": "user", "content": prompt}],
        )
        result = response["message"]["content"].strip()
        logger.debug("Profile synthesized successfully (%d chars)", len(result))
        return result, True
    except Exception as exc:
        logger.warning("LLM not available (%s). Using fallback text.", exc)
        fallback = (
            f"Professionista con ruolo {answers.get('current_role', 'N/A')} "
            f"e {answers.get('experience_years', 'N/A')} anni di esperienza. "
            f"Competenze principali: {answers.get('skills', 'N/A')}. "
            f"Preferisce lavoro {answers.get('work_mode', 'ibrido')} "
            f"a {answers.get('location', 'Italia')}."
        )
        return fallback, False


