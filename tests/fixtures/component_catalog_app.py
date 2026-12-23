"""
Catalogo isolato dei componenti UI di Junto (Livello 1 - Invarianti Visive).

Questa app di test NON e' esposta nella navigazione di ui/app.py: serve esclusivamente
a tests/e2e_visual_components.py per stressare i widget Streamlit con il tema reale
di Junto (ui/theme/css.py + ui/theme/tokens.py) in tutti gli stati critici.
"""
from __future__ import annotations

import sys
from pathlib import Path

_PROJECT_ROOT = Path(__file__).resolve().parent.parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

import streamlit as st

from ui.theme.css import build_css
from ui.widgets import multiselect, render_discrete_progress, render_kpi_card, render_page_header, svg_icon

st.set_page_config(
    page_title="Junto - Catalogo Componenti UI",
    page_icon=":material/search:",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.html("<script>document.documentElement.lang = 'it';</script>", unsafe_allow_javascript=True)
st.markdown(build_css("aurora-glass"), unsafe_allow_html=True)

LONG_OPTIONS = [
    "Intelligenza Artificiale e Machine Learning",
    "Data Engineering e Cloud Platform",
    "Sviluppo Software Full-Stack",
    "Consulenza Strategica e Digitale",
    "Fintech e Servizi Finanziari",
    "Automazione Industriale e Robotica",
    "Sanità Digitale e Biotech",
    "Energia Rinnovabile e Mobilità Sostenibile",
]

ZONE_OPTIONS = [
    "Nord-Ovest (Lombardia, Piemonte)",
    "Nord-Est (Veneto, Emilia-Romagna)",
    "Centro Italia (Lazio, Toscana)",
    "Sud e Isole",
    "Lavoro completamente da remoto",
]

with st.sidebar:
    st.markdown(
        f'<div class="junto-brand"><span class="junto-brand-icon">{svg_icon("search", size=20)}</span><span>Junto</span></div>',
        unsafe_allow_html=True,
    )
    st.caption("Catalogo isolato per la verifica visiva")
    st.divider()
    multiselect(
        "Zone in sidebar",
        ZONE_OPTIONS,
        default=ZONE_OPTIONS[:3],
        key="cat_sidebar_ms",
    )
    st.selectbox(
        "Ordinamento sidebar",
        ["Affinità decrescente", "Più recenti", "Stipendio decrescente"],
        key="cat_sidebar_sb",
    )
    st.button("Cambia profilo", icon=":material/swap_horiz:", width="stretch", key="cat_sidebar_btn")

render_page_header(
    "Catalogo componenti UI",
    subtitle="Stress test isolato dei widget con visione Aurora Glass.",
)

st.subheader("1. Multiselect negli stati critici")
multiselect(
    "Multiselect vuoto",
    ZONE_OPTIONS,
    default=[],
    key="cat_ms_empty",
)
multiselect(
    "Multiselect con un elemento",
    ZONE_OPTIONS,
    default=[ZONE_OPTIONS[0]],
    key="cat_ms_one",
)
multiselect(
    "Multiselect con molti elementi lunghi",
    LONG_OPTIONS,
    default=LONG_OPTIONS[:7],
    key="cat_ms_many",
)

st.subheader("2. Controlli affiancati in colonne")
col_a, col_b = st.columns(2)
with col_a:
    multiselect(
        "Modalità di lavoro",
        ["Remoto", "Ibrido", "In presenza"],
        default=["Remoto", "Ibrido"],
        key="cat_col_ms",
    )
with col_b:
    st.selectbox(
        "Annunci pubblicati",
        ["Qualsiasi data", "Ultimi 7 giorni", "Ultimi 14 giorni", "Ultimi 30 giorni"],
        key="cat_col_sb",
    )

col_c, col_d = st.columns(2)
with col_c:
    st.text_input(
        "Città specifiche",
        value="Milano, Torino, Bologna, Firenze",
        placeholder="es. Milano, Torino",
        key="cat_col_ti",
    )
with col_d:
    st.number_input(
        "Stipendio minimo (€/anno)",
        min_value=0,
        step=5000,
        value=45000,
        key="cat_col_ni",
    )

st.subheader("3. Input di testo, area di testo e pulsanti")
st.text_input(
    "Ruolo attuale o più recente",
    value="",
    placeholder="es. Data Scientist, Product Manager",
    key="cat_ti_empty",
)
st.text_area(
    "Competenze trasversali",
    value="Coordinamento di team multidisciplinari, comunicazione con stakeholder aziendali, gestione delle priorità su progetti complessi.",
    key="cat_ta_filled",
)

b1, b2, b3 = st.columns([2, 2, 1])
with b1:
    st.button("Salva modifiche", type="primary", width="stretch", key="cat_btn_primary")
with b2:
    st.button("Azzera filtri", width="stretch", key="cat_btn_secondary")
with b3:
    st.button("Rimanda", width="stretch", key="cat_btn_short")

st.subheader("4. Progress bar, KPI, badge, expander e tab")
render_discrete_progress(
    title="Digest di oggi",
    badge_text="Annuncio 4 di 10",
    current=4,
    total=10,
    footnote="La percentuale indica quanto l'annuncio è affine al tuo profilo (da 0% a 100%).",
)
k1, k2 = st.columns(2)
with k1:
    render_kpi_card("Totale valutati", 14, icon="list")
with k2:
    render_kpi_card("Piaciuti (≥4)", 7, icon="flame")

st.markdown(
    '<div>'
    '<span class="junto-badge junto-badge--top">88% affine</span>'
    '<span class="junto-badge junto-badge--mid">64% affine</span>'
    '<span class="junto-badge junto-badge--muted">42% affine</span>'
    '<span class="junto-chip">Python</span>'
    '<span class="junto-chip">SQL</span>'
    '<span class="junto-demo-pill">DEMO INTERATTIVA</span>'
    '</div>',
    unsafe_allow_html=True,
)

with st.expander("Leggi la descrizione completa", expanded=False):
    st.markdown(
        '<div class="junto-job-desc">'
        '<h4 class="junto-desc-heading">Responsabilità principali</h4>'
        '<p>Progettazione di pipeline affidabili e modelli di supporto alle decisioni in collaborazione con il team di prodotto.</p>'
        '<ul><li>Analisi dei requisiti e definizione degli indicatori di qualità</li>'
        '<li>Sviluppo e manutenzione del codice in produzione</li></ul>'
        '</div>',
        unsafe_allow_html=True,
    )
    multiselect(
        "Competenze nel pannello espanso",
        ["Python", "PostgreSQL", "Docker", "Playwright"],
        default=["Python", "Docker"],
        key="cat_exp_ms",
    )

tab_filters, tab_profile, tab_name = st.tabs(["Filtri del digest", "Dati del profilo", "Nome"])
with tab_filters:
    with st.form("cat_form_filters"):
        multiselect(
            "Settori da escludere nel form",
            LONG_OPTIONS,
            default=[LONG_OPTIONS[3], LONG_OPTIONS[4]],
            key="cat_tab_ms",
        )
        st.text_input("Parole escluse", value="stage, tirocinio", key="cat_tab_ti")
        f_col1, f_col2 = st.columns([3, 1])
        f_col1.form_submit_button("Salva filtri", type="primary")
        f_col2.form_submit_button("Azzera filtri")

with tab_profile:
    st.text_input("Ruolo nel tab profilo", value="Machine Learning Engineer", key="cat_tab2_ti")
    multiselect(
        "Settori del profilo",
        LONG_OPTIONS[:5],
        default=LONG_OPTIONS[:3],
        key="cat_tab2_ms",
    )

with tab_name:
    st.text_input("Nome del profilo", value="Elena Conti - Data & AI", key="cat_tab3_ti")
