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

# Splash "Sto scaldando i motori…": copre import pesanti e caricamento del modello,
# una sola volta per processo (vedi ui/splash.py).
from ui.splash import ensure_ready
ensure_ready()


def _has_profile() -> bool:
    # Niente cache_data: la guardia deve riflettere lo stato reale del DB
    # (es. subito dopo il completamento dell'onboarding nella stessa sessione).
    try:
        from db.connection import get_connection
        conn = get_connection()
        with conn.cursor() as cur:
            cur.execute("SELECT id FROM user_profile LIMIT 1")
            row = cur.fetchone()
        conn.close()
        return row is not None
    except Exception:
        return False


# ─── onboarding guard ─────────────────────────────────────────────────────────
# Senza profilo l'unica schermata è il wizard; la nav viene attivata solo dopo.
if not _has_profile():
    from onboarding.wizard import run as run_onboarding
    run_onboarding()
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

# Il refresh degli annunci sta nella pagina Daily Digest (dove ha effetto).
nav.run()
