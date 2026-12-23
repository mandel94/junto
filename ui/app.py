"""
Entry point Streamlit per Junto.
Avviare dalla root del progetto: streamlit run ui/app.py
"""
import html
import sys
from pathlib import Path

# Aggiunge la root del progetto al path in modo che i moduli (db, ranking, ecc.)
# siano importabili indipendentemente dalla directory di lavoro.
_PROJECT_ROOT = Path(__file__).parent.parent
if str(_PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(_PROJECT_ROOT))

# Initialize centralized logging before any other imports
from db.logging_config import initialize_logging
initialize_logging()

import streamlit as st
import logging
logger = logging.getLogger(__name__)

st.set_page_config(
    page_title="Junto - Ricerca di lavoro",
    page_icon=":material/search:",
    layout="wide",
    # "auto": su schermi stretti la sidebar parte chiusa e non copre il contenuto
    initial_sidebar_state="auto",
)

# Lingua del documento: Streamlit imposta lang="en", ma l'interfaccia è in italiano.
st.html("<script>document.documentElement.lang = 'it';</script>", unsafe_allow_javascript=True)

# Design system: inietta i design token una sola volta per run.
from ui.theme import inject_theme_css

# Tema (colori, font, forme) iniettato prima di tutto il resto, splash incluso.
inject_theme_css()

logger.info("Streamlit app started")

# Splash breve, una volta per sessione del browser (vedi ui/splash.py).
from ui.splash import show_splash
show_splash()

from demo.mode import is_demo_mode

# Il motore di preparazione parte subito, prima della scelta del profilo: prepara i
# profili attivi in ordine di ultimo uso (vedi ingestion/prep_engine.py).
# In modalità demo il motore di preparazione e lo scraping sono disattivati.
if not is_demo_mode():
    from ingestion.prep_engine import start_on_boot
    start_on_boot()


# ─── accesso: profilo richiesto prima di qualsiasi pagina ─────────────────────
# 1. nessun profilo nel DB  -> wizard per crearne uno
# 2. profili esistenti, nessuna selezione in questa sessione -> schermata di selezione
# 3. profilo selezionato -> app normale, con il profilo attivo in sidebar
from db.profiles import get_active_profile, clear_active_profile, list_profiles
from ui.profile_gate import render_gate
from ui.text import model_label
from ui.widgets import svg_icon

if st.session_state.get("creating_profile"):
    from onboarding.wizard import run as run_onboarding
    run_onboarding()
    st.stop()

active_profile = get_active_profile()
if active_profile is None:
    if not list_profiles():
        from onboarding.wizard import run as run_onboarding
        run_onboarding()
        st.stop()
    # nav nascosta: senza profilo non ci sono pagine da mostrare in sidebar
    st.navigation([st.Page(render_gate, title="Profili")], position="hidden").run()
    st.stop()

# ─── navigation ───────────────────────────────────────────────────────────────
# Slot sempre presente (anche vuoto), nella stessa posizione del gate: appena si entra in
# un profilo, il messaggio sostituisce subito le card, prima degli import e del caricamento
# del digest. Lo slot c'e' sempre per non spostare di una posizione gli elementi sotto.
from ui.profile_gate import ENTERING_KEY, loading_html

loading_slot = st.empty()
entering = st.session_state.pop(ENTERING_KEY, None)
if entering:
    loading_slot.markdown(loading_html(entering), unsafe_allow_html=True)

# st.navigation disattiva l'auto-discovery della cartella pages/ e dichiara qui
# l'unica nav dell'app (st.Page), con etichette e ordine controllati.
from ui.pages import digest, bookmarked, history, profile, settings, stats

p_digest = st.Page(digest.run, title="Digest di oggi", icon=":material/article:", url_path="digest", default=True)
p_bookmarked = st.Page(bookmarked.run, title="Salvati", icon=":material/bookmark_border:", url_path="bookmarked")
st.session_state["_nav_pages"] = {"digest": p_digest, "bookmarked": p_bookmarked}

nav = st.navigation(
    [
        p_digest,
        p_bookmarked,
        st.Page(history.run, title="Storico", icon=":material/history:", url_path="storico"),
        st.Page(profile.run, title="Profilo", icon=":material/person:", url_path="profilo"),
        st.Page(settings.run, title="Impostazioni", icon=":material/settings:", url_path="impostazioni"),
        st.Page(stats.run, title="Statistiche", icon=":material/bar_chart:", url_path="stats"),
    ]
)

with st.sidebar:
    # Non è un titolo (st.title): la pagina ha già il suo h1, e la sidebar non deve averne un altro
    st.markdown(
        '<div>'
        f'<div class="junto-brand"><span class="junto-brand-icon">{svg_icon("search", size=20)}</span>'
        '<span>Junto</span></div>'
        '<div class="junto-brand-sub">Agente per la ricerca di lavoro</div>'
        '</div>',
        unsafe_allow_html=True,
    )
    if is_demo_mode():
        from demo.ui import render_demo_sidebar_box
        render_demo_sidebar_box()

    role_sub = str((active_profile.onboarding_answers or {}).get("current_role") or "").strip()
    role_html = (
        f'<div class="junto-sidebar-profile-meta">{html.escape(role_sub)}</div>'
        if role_sub
        else ""
    )
    st.markdown(
        '<div class="junto-sidebar-profile">'
        f'<div class="junto-sidebar-profile-name">{html.escape(active_profile.name)}</div>'
        f'{role_html}'
        f'<div class="junto-sidebar-profile-meta">Modello: {html.escape(model_label(active_profile.model_phase))}</div>'
        '</div>',
        unsafe_allow_html=True,
    )
    # on_click esegue clear_active_profile prima del body al rerun: uscita immediata al Profile Gate
    st.button(
        "Cambia profilo",
        icon=":material/swap_horiz:",
        width="stretch",
        key="switch_profile_btn",
        on_click=clear_active_profile,
    )

# Il refresh degli annunci sta nella pagina Daily Digest (dove ha effetto).
loading_slot.empty()
nav.run()
