"""
Entry point Streamlit per Junto.
Avviare dalla root del progetto: streamlit run ui/app.py
"""
import sys
from pathlib import Path
from time import time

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
    page_title="Junto — Job Agent",
    page_icon="🔍",
    layout="wide",
    initial_sidebar_state="expanded",
)

# Design system: inietta i design token una sola volta per run.
from ui.theme import inject_theme_css

# Tema (colori, font, forme) iniettato prima di tutto il resto, splash incluso.
inject_theme_css()

logger.info("Streamlit app started")

# Splash breve, una volta per sessione del browser (vedi ui/splash.py).
from ui.splash import show_splash
show_splash()

# Il motore di preparazione parte subito, prima della scelta del profilo: prepara i
# profili attivi in ordine di ultimo uso (vedi ingestion/prep_engine.py).
from ingestion.prep_engine import start_on_boot
start_on_boot()


# ─── accesso: profilo richiesto prima di qualsiasi pagina ─────────────────────
# 1. nessun profilo nel DB  → wizard per crearne uno
# 2. profili esistenti, nessuna selezione in questa sessione → schermata di selezione
# 3. profilo selezionato → app normale, con il profilo attivo in sidebar
from db.profiles import list_profiles, get_active_profile, clear_active_profile
from ui.profile_gate import render_gate

if not list_profiles() or st.session_state.get("creating_profile"):
    from onboarding.wizard import run as run_onboarding
    run_onboarding()
    st.stop()

active_profile = get_active_profile()
if active_profile is None:
    render_gate()
    st.stop()

# ─── navigation ───────────────────────────────────────────────────────────────
# st.navigation disattiva l'auto-discovery della cartella pages/ e dichiara qui
# l'unica nav dell'app (st.Page), con etichette e ordine controllati.
from ui.pages import digest, bookmarked, history, profile, stats

nav = st.navigation(
    [
        st.Page(digest.run, title="Daily Digest", icon="📋", url_path="digest", default=True),
        st.Page(bookmarked.run, title="Bookmarked", icon="🔖", url_path="bookmarked"),
        st.Page(history.run, title="Storico", icon="🕘", url_path="storico"),
        st.Page(profile.run, title="Profilo", icon="👤", url_path="profilo"),
        st.Page(stats.run, title="Stats", icon="📊", url_path="stats"),
    ]
)

with st.sidebar:
    st.title("🔍 Junto")
    st.caption("Job Search Agent")
    st.divider()
    st.markdown(f"**Profilo:** {active_profile.name}")
    if st.button("🔁 Cambia profilo", use_container_width=True, key="switch_profile_btn"):
        clear_active_profile()
        st.rerun()

# Il refresh degli annunci sta nella pagina Daily Digest (dove ha effetto).
nav.run()
