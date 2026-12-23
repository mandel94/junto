"""
Splash di avvio: un'animazione breve (circa 1,6 s) mostrata una volta per sessione del browser.

È solo CSS: non carica nulla e non blocca lo script. Il motore che prepara gli annunci
(modello di embedding incluso) parte in un processo separato, quindi lo splash non deve
aspettare niente. Il pannello sparisce da solo con una dissolvenza.

Colori e font arrivano dalle variabili CSS del tema (ui/theme/css.py).
"""
import html

import streamlit as st

from ui.widgets import svg_icon

SPLASH_KEY = "splash_shown"
SPLASH_SECONDS = 1.6

_SPLASH_CSS = f"""
<style>
.junto-splash {{
  position: fixed; inset: 0; z-index: 2147483000;  /* sopra sidebar e header di Streamlit */
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  background: var(--background);
  color: var(--text);
  font-family: var(--font-body);
  text-align: center; padding: var(--space-4);
  pointer-events: none;
  animation: junto-splash-out {SPLASH_SECONDS}s ease forwards;
}}
.junto-splash .logo {{ font-size: 3rem; margin-bottom: var(--space-2); }}
.junto-splash h1 {{
  font-family: var(--font-display); font-size: 1.75rem; font-weight: 700;
  margin: 0 0 var(--space-1) 0; color: var(--text);
}}
.junto-splash .sub {{ color: var(--text-muted); font-size: 0.95rem; margin-bottom: var(--space-4); }}
.junto-splash .ring {{
  width: 64px; height: 64px; border-radius: 50%;
  border: 6px solid var(--border);
  border-top-color: var(--action);
  animation: junto-spin 0.9s linear infinite;
}}
@keyframes junto-spin {{ to {{ transform: rotate(360deg); }} }}
@keyframes junto-splash-out {{
  0%, 65% {{ opacity: 1; visibility: visible; }}
  100% {{ opacity: 0; visibility: hidden; }}
}}
@media (prefers-reduced-motion: reduce) {{
  .junto-splash {{ animation-duration: 0.3s; }}
  .junto-splash .ring {{ animation-duration: 3s; }}
}}
</style>
"""


def _splash_html() -> str:
    return (
        _SPLASH_CSS
        + '<div class="junto-splash" role="status" aria-live="polite">'
        + f'<div class="logo">{svg_icon("search", size=44)}</div>'
        + f"<h1>{html.escape('Junto')}</h1>"
        + f'<div class="sub">{html.escape("Il tuo agente per la ricerca di lavoro")}</div>'
        + '<div class="ring"></div>'
        + "</div>"
    )


def show_splash() -> None:
    """
    Mostra lo splash al primo caricamento della sessione.

    Lo slot (st.empty) c'e' sempre, anche quando lo splash non va mostrato: se il numero di
    elementi cambiasse tra il primo caricamento e i successivi, tutti gli elementi sotto
    scalerebbero di una posizione e Streamlit ricreerebbe i widget, azzerando quanto
    l'utente sta scrivendo.
    """
    slot = st.empty()
    if st.session_state.get(SPLASH_KEY):
        return
    st.session_state[SPLASH_KEY] = True
    slot.markdown(_splash_html(), unsafe_allow_html=True)
