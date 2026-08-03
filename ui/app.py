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
from design_tokens import inject_theme_css
inject_theme_css()

logger.info("Streamlit app started")

@st.cache_data()
def _has_profile() -> bool:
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


# ─── sidebar navigation ───────────────────────────────────────────────────────

with st.sidebar:
    st.title("🔍 Junto")
    st.caption("Job Search Agent")
    st.divider()
    page = st.radio(
        "Navigazione",
        ["Daily Digest", "Bookmarked", "Storico", "Profilo", "Stats"],
        label_visibility="collapsed",
    )
    
    st.divider()
    
    # ── Pulsante Refresh Jobs (solo se profilo esiste) ────────────────────────
    if _has_profile():
        if st.button("🔄 Aggiorna job", use_container_width=True, key="refresh_jobs_btn"):
            st.session_state.trigger_refresh = True


# ─── routing ──────────────────────────────────────────────────────────────────

if not _has_profile():
    from onboarding.wizard import run as run_onboarding
    run_onboarding()
else:
    if page == "Daily Digest":
        from ui.pages.digest import run
        run()
    elif page == "Bookmarked":
        from ui.pages.bookmarked import run
        run()
    elif page == "Storico":
        from ui.pages.history import run
        run()
    elif page == "Profilo":
        from ui.pages.profile import run
        run()
    elif page == "Stats":
        from ui.pages.stats import run
        run()
