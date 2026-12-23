"""
Wizard di onboarding multi-step in Streamlit.
Raccoglie le risposte in 4 blocchi, poi usa l'LLM locale per generare
un profile_text narrativo e lo salva con il suo embedding in user_profile.
"""
import json
import logging
import threading
import time
from pathlib import Path

import streamlit as st

from db.connection import get_connection
from demo.mode import is_demo_mode
from demo.synthesizer import synthesize_profile_deterministic
from ollama_client import get_ollama_client, get_ollama_model
from db.logging_config import initialize_logging
from ui.widgets import multiselect, render_discrete_progress, render_page_header
from ranking.filters import GEO_AREAS, from_answers as filters_from_answers

# Initialize logging for onboarding module
initialize_logging()
logger = logging.getLogger(__name__)

STEPS = [
    "A. Identità professionale",
    "B. Competenze",
    "C. Preferenze lavorative",
    "D. Filtri negativi",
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
    render_page_header(
        "Benvenuto in Junto",
        subtitle="Rispondi a queste domande una volta sola: il tuo profilo verrà usato per personalizzare la selezione degli annunci.",
    )
    logger.info("Onboarding wizard started")

    if "ob_step" not in st.session_state:
        st.session_state.ob_step = 0
    if "ob_answers" not in st.session_state:
        st.session_state.ob_answers = {}

    # Profilo appena creato: resta solo il pulsante per entrare nel digest
    if st.session_state.get("ob_done"):
        _step_done()
        return

    if is_demo_mode():
        from demo.ui import render_demo_wizard_notice
        render_demo_wizard_notice()

    step = st.session_state.ob_step
    pct = int(round(((step + 1) / len(STEPS)) * 100))

    with st.container(border=True, key="ag_card_wizard"):
        render_discrete_progress(
            title=f"Passo {step + 1} di {len(STEPS)} · {STEPS[step]}",
            badge_text=f"{pct}% completato",
            current=step + 1,
            total=len(STEPS),
            inline=True,
        )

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

def _k(answers: dict, field: str, default, cast=None) -> str:
    """
    Restituisce una key stabile per il widget `field`, inizializzando
    session_state dalla risposta salvata. Non va passato `value=`/`default=`
    dal dizionario delle risposte: cambierebbe l'identità del widget a ogni
    modifica e Streamlit scarterebbe quanto digitato.
    """
    key = f"ob_w_{field}"
    if key not in st.session_state:
        val = answers.get(field, default)
        if cast is not None:
            val = cast(val or 0)
        st.session_state[key] = list(val) if isinstance(val, list) else val
    return key


def _clear_widget_state() -> None:
    for k in [k for k in st.session_state if str(k).startswith("ob_w_")]:
        del st.session_state[k]

def _step_a() -> None:
    a = st.session_state.ob_answers
    st.header("A. Identità professionale")

    a["profile_name"] = st.text_input(
        "Come vuoi chiamare questo profilo?",
        key=_k(a, "profile_name", ""),
        placeholder="es. Ricerca 2026, Lavoro estate, Plan B",
        help="Il nome compare nella schermata di selezione profilo.",
    )
    a["current_role"] = st.text_input(
        "Qual è il tuo ruolo attuale o più recente?",
        key=_k(a, "current_role", ""),
        placeholder="es. Backend Engineer, Data Analyst...",
        help="Serve per cercare annunci con titoli in linea con il tuo percorso.",
    )
    a["experience_years"] = st.selectbox(
        "Quanti anni di esperienza hai in totale?",
        ["0–1", "2–5", "6–10", "10+"],
        key=_k(a, "experience_years", "2–5"),
        help="Aiuta a mettere in evidenza le offerte più adatte alla tua esperienza.",
    )
    a["industries"] = multiselect(
        "In quale settore/industria hai lavorato principalmente?",
        INDUSTRIES,
        key=_k(a, "industries", []),
    )
    a["industries_other"] = st.text_input(
        "Altro settore (specifica, opzionale)",
        key=_k(a, "industries_other", ""),
    )
    seniority_labels = {
        "junior": "Junior",
        "mid": "Intermedio",
        "senior": "Senior",
        "lead": "Lead / Responsabile",
        "exec": "Dirigente",
    }
    a["seniority_target"] = st.selectbox(
        "Qual è il tuo livello cercato?",
        ["junior", "mid", "senior", "lead", "exec"],
        format_func=lambda v: seniority_labels.get(v, v),
        key=_k(a, "seniority_target", "mid"),
    )

    from db.profiles import list_profiles
    has_existing = bool(list_profiles())
    col_back, _, col_next = st.columns([2.2, 3.6, 1.4])
    with col_back:
        if has_existing and st.button("← Torna alla selezione profilo", key="back_to_gate", width="stretch"):
            st.session_state.pop("creating_profile", None)
            st.session_state.pop("ob_step", None)
            st.session_state.pop("ob_answers", None)
            _clear_widget_state()
            st.rerun()
    with col_next:
        if st.button("Avanti →", type="primary", key="next_a", width="stretch"):
            if not a.get("current_role", "").strip():
                st.error("Inserisci almeno il tuo ruolo attuale.")
            else:
                st.session_state.ob_step += 1
                st.rerun()


def _step_b() -> None:
    a = st.session_state.ob_answers
    st.header("B. Competenze")

    a["skills"] = st.text_input(
        "Elenca le tue 5 competenze tecniche principali (separate da virgola)",
        key=_k(a, "skills", ""),
        placeholder="es. Python, SQL, AWS, React, Docker",
        help="Verranno evidenziate sugli annunci compatibili nel Digest.",
    )
    a["soft_skills"] = st.text_area(
        "Competenze trasversali che vuoi valorizzare (opzionale)",
        key=_k(a, "soft_skills", ""),
        placeholder="es. leadership, comunicazione, problem solving",
    )
    a["skills_to_learn"] = st.text_input(
        "Tecnologie/strumenti che vuoi imparare (opzionale)",
        key=_k(a, "skills_to_learn", ""),
        placeholder="es. Rust, Kubernetes, automazione AI",
        help="Utile per includere anche ruoli con margine di crescita.",
    )

    col1, _, col2 = st.columns([1.6, 4.0, 1.4])
    with col1:
        if st.button("← Indietro", key="back_b", width="stretch"):
            st.session_state.ob_step -= 1
            st.rerun()
    with col2:
        if st.button("Avanti →", type="primary", key="next_b", width="stretch"):
            if not a.get("skills", "").strip():
                st.error("Inserisci almeno una competenza tecnica.")
            else:
                st.session_state.ob_step += 1
                st.rerun()


def _step_c() -> None:
    a = st.session_state.ob_answers
    st.header("C. Preferenze lavorative")

    a["work_mode"] = st.selectbox(
        "Modalità di lavoro preferita",
        ["remoto", "ibrido", "in presenza"],
        key=_k(a, "work_mode", "ibrido"),
    )
    a["geo_areas"] = multiselect(
        "In quali zone cerchi lavoro?",
        list(GEO_AREAS),
        format_func=GEO_AREAS.get,
        key=_k(a, "geo_areas", []),
        help="Puoi cambiare zona in qualsiasi momento dalla pagina Impostazioni. "
             "Se non scegli nulla, cerco in Italia.",
    )
    a["cities"] = st.text_input(
        "Città specifiche (opzionale, separate da virgola)",
        key=_k(a, "cities", ""),
        placeholder="es. Milano, Torino",
    )
    a["location"] = ", ".join([GEO_AREAS[g] for g in a["geo_areas"]] + _split(a["cities"]))
    a["relocation"] = st.selectbox(
        "Disponibile a trasferte o trasferimento?",
        ["no", "occasionali", "sì"],
        key=_k(a, "relocation", "no"),
    )

    st.markdown("**Range salariale atteso (€/anno, opzionale)**")
    col_s1, col_s2 = st.columns(2)
    with col_s1:
        a["salary_min"] = st.number_input(
            "Minimo", min_value=0, step=5_000, key=_k(a, "salary_min", 0, int)
        )
    with col_s2:
        a["salary_max"] = st.number_input(
            "Massimo", min_value=0, step=5_000, key=_k(a, "salary_max", 0, int)
        )

    a["company_size"] = multiselect(
        "Dimensione aziendale preferita",
        ["startup", "PMI", "corporate", "qualsiasi"],
        key=_k(a, "company_size", ["qualsiasi"]),
    )

    col1, _, col2 = st.columns([1.6, 4.0, 1.4])
    with col1:
        if st.button("← Indietro", key="back_c", width="stretch"):
            st.session_state.ob_step -= 1
            st.rerun()
    with col2:
        if st.button("Avanti →", type="primary", key="next_c", width="stretch"):
            if a["salary_min"] and a["salary_max"] and a["salary_min"] > a["salary_max"]:
                st.error("Il minimo non può essere superiore al massimo. Correggi il range salariale.")
            else:
                st.session_state.ob_step += 1
                st.rerun()


def _step_d() -> None:
    a = st.session_state.ob_answers
    st.header("D. Filtri negativi (deal-breaker)")

    a["excluded_roles"] = st.text_area(
        "Ruoli/titoli che NON vuoi vedere",
        key=_k(a, "excluded_roles", ""),
        placeholder="es. Sales Manager, Support Agent",
    )
    a["excluded_sectors"] = multiselect(
        "Settori che vuoi escludere",
        EXCLUDED_SECTORS,
        key=_k(a, "excluded_sectors", []),
    )
    a["other_exclusions"] = st.text_area(
        "Altro da tenere fuori (opzionale)",
        key=_k(a, "other_exclusions", ""),
    )

    col1, _, col2 = st.columns([1.6, 3.2, 2.2])
    with col1:
        if st.button("← Indietro", key="back_d", width="stretch"):
            st.session_state.ob_step -= 1
            st.rerun()
    with col2:
        if st.button("Completa onboarding →", type="primary", key="next_d", width="stretch"):
            st.session_state.ob_step += 1
            st.rerun()


SUMMARY_LABELS = [
    ("Nome del profilo", "profile_name"),
    ("Ruolo attuale", "current_role"),
    ("Anni di esperienza", "experience_years"),
    ("Settori", "industries"),
    ("Altro settore", "industries_other"),
    ("Seniority target", "seniority_target"),
    ("Competenze tecniche", "skills"),
    ("Competenze trasversali", "soft_skills"),
    ("Da imparare", "skills_to_learn"),
    ("Modalità di lavoro", "work_mode"),
    ("Zone e città", "location"),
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
        return ", ".join(GEO_AREAS.get(str(v), str(v)) for v in value) if value else "non indicato"
    if isinstance(value, (int, float)):
        return f"{int(value):,}".replace(",", ".") if value else "non indicato"
    return str(value).strip() if value not in (None, "") else "non indicato"


_TIMING_FILE = Path("data") / "onboarding_timing.json"
_DEFAULT_SECONDS = 40.0


def _expected_seconds() -> float:
    """Durata dell'ultima creazione profilo su questo computer; una stima prudente la prima volta."""
    try:
        return max(float(json.loads(_TIMING_FILE.read_text(encoding="utf-8"))["seconds"]), 5.0)
    except (OSError, ValueError, KeyError):
        return _DEFAULT_SECONDS


def _remember_duration(seconds: float) -> None:
    try:
        _TIMING_FILE.parent.mkdir(parents=True, exist_ok=True)
        _TIMING_FILE.write_text(json.dumps({"seconds": round(seconds, 1)}), encoding="utf-8")
    except OSError:
        logger.debug("Could not store onboarding timing", exc_info=True)


def _build_with_progress(answers: dict) -> tuple[str, bool, object]:
    """
    Sintesi del profilo ed embedding in un thread, mentre la pagina mostra una barra con
    tempo trascorso e stima. Il thread non tocca Streamlit.
    """
    result: dict = {}

    def _work() -> None:
        try:
            # L'import del modello e' lento la prima volta: sta nel thread, cosi' la barra gia' si muove
            from ingestion.embedder import embed_single
            text, by_llm = _synthesize_profile(answers)
            result["value"] = (text, by_llm, embed_single(f"query: {text}"))
        except Exception as exc:  # noqa: BLE001 - l'errore torna al thread della pagina
            result["error"] = exc

    demo = is_demo_mode()
    expected = 3.5 if demo else _expected_seconds()
    started = time.time()
    bar = st.progress(0.0, text="Sto creando il tuo profilo")
    thread = threading.Thread(target=_work, daemon=True)
    thread.start()
    while thread.is_alive():
        elapsed = time.time() - started
        left = expected - elapsed
        eta = f"circa {int(left) + 1} s rimanenti" if left > 3 else "ancora qualche secondo"
        bar.progress(min(elapsed / expected, 0.95),
                     text=f"Sto creando il tuo profilo · {int(elapsed)} s trascorsi · {eta}")
        time.sleep(0.4)
    thread.join()
    if "error" in result:
        raise result["error"]
    if not demo:
        _remember_duration(time.time() - started)
    bar.progress(1.0, text="Profilo creato")
    return result["value"]


def _split(text: str) -> list[str]:
    return [p.strip() for p in str(text or "").split(",") if p.strip()]


def _step_summary() -> None:
    a = st.session_state.ob_answers
    body = st.empty()
    save_clicked = False
    with body.container():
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
            save_clicked = st.button("Salva profilo e inizia", type="primary", key="save_profile")

    if not save_clicked:
        return

    body.empty()                      # via riepilogo e pulsanti: resta solo la barra
    logger.info("Profile save started by user")
    profile_text, generated_by_llm, emb = _build_with_progress(a)
    from db.profiles import create_profile, list_profiles, set_active_profile
    answers = {k: v for k, v in a.items() if k != "profile_name"}
    name = a.get("profile_name", "") or f"Profilo {len(list_profiles()) + 1}"
    new_id = create_profile(name, answers, profile_text, emb, filters=filters_from_answers(answers))
    set_active_profile(new_id)
    logger.info("Profile saved successfully")
    # La pagina si ridisegna con un solo pulsante: "Apri il Daily Digest" prende il posto di "Salva"
    st.session_state["ob_done"] = {"llm": generated_by_llm}
    st.rerun()


def _step_done() -> None:
    done = st.session_state["ob_done"]
    st.header("Il tuo profilo è pronto")
    if is_demo_mode():
        from demo.ui import render_demo_synthesis_notice
        render_demo_synthesis_notice()
    elif not done.get("llm"):
        st.warning("Ho usato una sintesi semplificata del profilo. "
                   "Puoi rigenerarla in qualsiasi momento dalla pagina Impostazioni.")
    if st.button("Apri il Daily Digest →", type="primary", key="open_digest"):
        for key in ("ob_done", "creating_profile", "ob_step", "ob_answers"):
            st.session_state.pop(key, None)
        _clear_widget_state()
        st.rerun()


# ─── helpers ──────────────────────────────────────────────────────────────────

def _synthesize_profile(answers: dict) -> tuple[str, bool]:
    """
    Restituisce (testo, generato_dall_llm). In modalità demo usa un generatore
    deterministico senza chiamare Ollama. In produzione, se Ollama non risponde usa
    un testo semplificato e lo segnala, così la UI può avvisare l'utente.
    """
    if is_demo_mode():
        return synthesize_profile_deterministic(answers), False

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


