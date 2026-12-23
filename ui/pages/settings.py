"""
Impostazioni del profilo: nome, filtri del digest e dati del profilo.

- Filtri: si applicano subito al digest (vedi ranking/filters.py). Cambiare la zona
  geografica fa anche cercare nuovi annunci in quella zona.
- Dati del profilo: modificarli rigenera la sintesi e l'embedding del profilo.
- Ogni gruppo e' un form: i widget non ricaricano la pagina a ogni modifica e il salvataggio
  e' un'azione esplicita.
"""
import sys
from pathlib import Path

import streamlit as st

from ui.widgets import multiselect, render_page_header

_ROOT = Path(__file__).parent.parent.parent
if str(_ROOT) not in sys.path:
    sys.path.insert(0, str(_ROOT))

from db.connection import get_connection
from db.profiles import (
    get_active_profile, mark_stale, reset_digest_state, update_answers, update_filters, update_name,
)
from demo.mode import is_demo_mode
from demo.store import get_demo_store
from ranking.filters import (
    COMPANY_SIZES, GEO_AREAS, JOB_TYPES, MAX_AGE_CHOICES, SECTORS, SENIORITY, WORK_MODES,
    normalize, summarize,
)

EXPERIENCE = ["0–1", "2–5", "6–10", "10+"]
SENIORITY_TARGET = ["junior", "mid", "senior", "lead", "exec"]
SENIORITY_LABELS = {
    "junior": "Junior", "mid": "Intermedio", "senior": "Senior",
    "lead": "Lead / Responsabile", "exec": "Dirigente",
}
WORK_MODE_PREF = ["remoto", "ibrido", "in presenza"]
RELOCATION = ["no", "occasionali", "sì"]


def _seed(key: str, value) -> str:
    """Valore iniziale del widget dal database, una volta sola: dopo comanda l'utente."""
    if key not in st.session_state:
        st.session_state[key] = list(value) if isinstance(value, list) else value
    return key


def _count_available(profile_id: int) -> int:
    if is_demo_mode():
        return len(get_demo_store().candidate_job_ids(profile_id))
    from ranking.scorer import candidate_job_ids
    conn = get_connection()
    try:
        with conn.cursor() as cur:
            return len(candidate_job_ids(cur, profile_id))
    finally:
        conn.close()


def _flash() -> None:
    message = st.session_state.pop("settings_flash", None)
    if message:
        st.success(message)


# ─── filtri ──────────────────────────────────────────────────────────────────

def _filters_tab(profile) -> None:
    pid = profile.id
    current = normalize(profile.digest_filters)
    k = lambda name: f"flt_{pid}_{name}"  # noqa: E731

    active = summarize(current)
    st.caption("Filtri attivi: " + (" · ".join(active) if active else "nessuno, vedi tutti gli annunci."))

    with st.form(f"filters_{pid}"):
        st.subheader("Dove")
        areas = multiselect("Zone", list(GEO_AREAS), format_func=GEO_AREAS.get,
                               key=_seed(k("areas"), current["geo_areas"]))
        cities = st.text_input("Città specifiche, separate da virgola",
                               key=_seed(k("cities"), ", ".join(current["cities"])),
                               placeholder="es. Milano, Torino")
        st.caption(
            "Il luogo di un annuncio è un testo libero scritto dall'azienda, per esempio "
            "«Milan, Lombardy, Italy». Per questo le zone si scelgono da un elenco e il confronto "
            "riconosce anche i nomi inglesi delle città. Gli annunci senza luogo restano visibili. "
            "Senza zone né città cerco in Italia."
        )

        st.subheader("Come lavori")
        modes = multiselect("Modalità di lavoro", WORK_MODES, key=_seed(k("modes"), current["work_modes"]),
                               help="Vuoto = tutte le modalità.")
        job_types = multiselect("Tipo di contratto", list(JOB_TYPES), format_func=JOB_TYPES.get,
                                   key=_seed(k("types"), current["job_types"]), help="Vuoto = tutti.")
        seniority = multiselect("Livello", list(SENIORITY), format_func=SENIORITY.get,
                                   key=_seed(k("seniority"), current["seniority"]),
                                   help="Vuoto = tutti. Gli annunci senza livello restano visibili.")

        st.subheader("Azienda e stipendio")
        sizes = multiselect("Dimensione dell'azienda", list(COMPANY_SIZES), format_func=COMPANY_SIZES.get,
                               key=_seed(k("sizes"), current["company_sizes"]), help="Vuoto = tutte.")
        unknown = st.checkbox("Mostra anche gli annunci che non indicano la dimensione",
                              key=_seed(k("unknown"), current["include_unknown_size"]),
                              help="Molti annunci non la indicano: se togli la spunta ne vedrai molti meno.")
        salary = st.number_input("Stipendio minimo (€ all'anno)", min_value=0, step=5_000,
                                 key=_seed(k("salary"), current["min_salary"]),
                                 help="0 = nessun minimo. Gli annunci senza stipendio restano visibili.")
        age = st.selectbox("Annunci pubblicati", list(MAX_AGE_CHOICES), format_func=MAX_AGE_CHOICES.get,
                           key=_seed(k("age"), current["max_age_days"] if current["max_age_days"] in MAX_AGE_CHOICES else 0))

        st.subheader("Cosa escludere")
        title_keywords = st.text_input(
            "Parole chiave da escludere nei titoli (opzionale, separate da virgola)",
            key=_seed(k("title_keywords"), ", ".join(current["excluded_title_keywords"])),
            placeholder="es. stage, tirocinio, sales, agente",
            help="Esclude gli annunci che contengono queste parole nel titolo (sia per i consigliati sia per l'esplorazione).",
        )
        keywords = st.text_area("Parole da escludere nel titolo o nel nome dell'azienda, separate da virgola",
                                key=_seed(k("keywords"), ", ".join(current["excluded_keywords"])),
                                placeholder="es. Sales Manager, stage")
        sectors = multiselect("Settori da escludere", SECTORS, key=_seed(k("sectors"), current["excluded_sectors"]))

        col_save, col_reset = st.columns([3, 1])
        saved = col_save.form_submit_button("Salva filtri", type="primary")
        reset = col_reset.form_submit_button("Azzera filtri")

    if not (saved or reset):
        return

    new = normalize({}) if reset else normalize({
        "geo_areas": areas, "cities": cities, "work_modes": modes, "company_sizes": sizes,
        "include_unknown_size": unknown, "min_salary": salary, "seniority": seniority,
        "job_types": job_types, "max_age_days": age,
        "excluded_title_keywords": title_keywords,
        "excluded_keywords": keywords,
        "excluded_sectors": sectors,
    })
    where_changed = (new["geo_areas"], new["cities"]) != (current["geo_areas"], current["cities"])
    update_filters(pid, new, search_again=where_changed)
    reset_digest_state()
    if reset:
        for name in ("areas", "cities", "modes", "sizes", "unknown", "salary", "seniority", "types",
                     "age", "title_keywords", "keywords", "sectors"):
            st.session_state.pop(k(name), None)
    if where_changed and not is_demo_mode():
        from ingestion.prep_engine import request as request_preparation
        request_preparation([pid], priority=pid)
        st.session_state["settings_flash"] = (
            "Filtri salvati. Cerco annunci nelle nuove zone: l'avanzamento si vede nel Digest.")
    else:
        n = _count_available(pid)
        st.session_state["settings_flash"] = (
            f"Filtri salvati. Il prossimo digest sceglie tra {n} annunci disponibili."
            if n else "Filtri salvati. Con questi filtri non c'è nessun annuncio disponibile: "
                      "prova ad allargarli o clicca «Cerca nuovi annunci» nel Digest.")
    st.rerun()


# ─── dati del profilo ────────────────────────────────────────────────────────

def _details_tab(profile) -> None:
    from onboarding.wizard import INDUSTRIES, _build_with_progress

    pid = profile.id
    a = profile.onboarding_answers or {}
    k = lambda name: f"det_{pid}_{name}"  # noqa: E731

    def _choice(options, value, default):
        return value if value in options else default

    if is_demo_mode():
        from demo.ui import render_demo_synthesis_notice
        render_demo_synthesis_notice()

    with st.form(f"details_{pid}"):
        role = st.text_input("Ruolo attuale o più recente", key=_seed(k("role"), a.get("current_role", "")))
        exp = st.selectbox("Anni di esperienza", EXPERIENCE,
                           key=_seed(k("exp"), _choice(EXPERIENCE, a.get("experience_years"), "2–5")))
        target = st.selectbox("Livello cercato", SENIORITY_TARGET,
                              format_func=lambda v: SENIORITY_LABELS.get(v, v),
                              key=_seed(k("target"), _choice(SENIORITY_TARGET, a.get("seniority_target"), "mid")))
        industries = multiselect("Settori in cui hai lavorato", INDUSTRIES,
                                    key=_seed(k("industries"), [i for i in a.get("industries", []) if i in INDUSTRIES]))
        skills = st.text_input("Competenze tecniche principali, separate da virgola",
                               key=_seed(k("skills"), a.get("skills", "")))
        soft = st.text_area("Competenze trasversali", key=_seed(k("soft"), a.get("soft_skills", "")))
        learn = st.text_input("Cosa vuoi imparare", key=_seed(k("learn"), a.get("skills_to_learn", "")))
        mode = st.selectbox("Modalità di lavoro preferita", WORK_MODE_PREF,
                            key=_seed(k("mode"), _choice(WORK_MODE_PREF, a.get("work_mode"), "ibrido")))
        reloc = st.selectbox("Trasferte o trasferimento", RELOCATION,
                             key=_seed(k("reloc"), _choice(RELOCATION, a.get("relocation"), "no")))
        col1, col2 = st.columns(2)
        sal_min = col1.number_input("Stipendio atteso minimo (€/anno)", min_value=0, step=5_000,
                                    key=_seed(k("sal_min"), int(a.get("salary_min") or 0)))
        sal_max = col2.number_input("Stipendio atteso massimo (€/anno)", min_value=0, step=5_000,
                                    key=_seed(k("sal_max"), int(a.get("salary_max") or 0)))
        st.caption(
            "Salvando rigenero subito la sintesi del profilo e aggiorno il punteggio degli annunci nel catalogo demo."
            if is_demo_mode()
            else "Salvando rigenero la sintesi del profilo, che guida la ricerca e la selezione degli annunci. "
                 "Ci vuole circa mezzo minuto."
        )
        saved = st.form_submit_button("Salva e rigenera il profilo", type="primary")

    if not saved:
        return
    if not role.strip():
        st.error("Inserisci almeno il tuo ruolo.")
        return
    if sal_min and sal_max and sal_min > sal_max:
        st.error("Il minimo non può essere superiore al massimo.")
        return

    new_answers = {
        **a, "current_role": role.strip(), "experience_years": exp, "seniority_target": target,
        "industries": industries, "skills": skills, "soft_skills": soft, "skills_to_learn": learn,
        "work_mode": mode, "relocation": reloc, "salary_min": sal_min, "salary_max": sal_max,
    }
    text, by_llm, emb = _build_with_progress(new_answers)
    update_answers(pid, new_answers, text, emb)
    mark_stale(pid)
    reset_digest_state()
    st.session_state["settings_flash"] = (
        "Profilo aggiornato."
        if (by_llm or is_demo_mode())
        else "Profilo aggiornato con una sintesi semplificata: riprova più tardi per rigenerarla."
    )
    st.rerun()


# ─── nome ────────────────────────────────────────────────────────────────────

def _name_tab(profile) -> None:
    with st.form(f"name_{profile.id}"):
        name = st.text_input("Nome del profilo", key=_seed(f"name_{profile.id}_value", profile.name))
        saved = st.form_submit_button("Salva nome", type="primary")
    if saved:
        if not name.strip():
            st.error("Il nome non può essere vuoto.")
            return
        update_name(profile.id, name)
        st.session_state["settings_flash"] = "Nome aggiornato."
        st.rerun()


# ─── pagina ──────────────────────────────────────────────────────────────────

def run() -> None:
    profile = get_active_profile()
    if profile is None:
        st.warning("Nessun profilo selezionato.")
        return

    render_page_header("Impostazioni", subtitle=f"Profilo: {profile.name}", icon="settings")
    _flash()

    tab_filters, tab_details, tab_name = st.tabs(["Filtri del digest", "Dati del profilo", "Nome"])
    with tab_filters:
        _filters_tab(profile)
    with tab_details:
        _details_tab(profile)
    with tab_name:
        _name_tab(profile)
