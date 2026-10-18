"""
Splash screen di avvio.

Al primo avvio Junto importa librerie pesanti (torch, sentence-transformers, ~20 s)
e carica in memoria il modello di embedding (dalla cache locale). Senza splash la
pagina resta vuota per tutto quel tempo. Questo modulo mostra un'animazione
"Sto scaldando i motori…" e fa il lavoro di warm-up una sola volta per processo.

Nota: lo stato `_READY` è a livello di modulo, quindi sopravvive ai rerun di Streamlit
e vale per tutte le sessioni. Dopo il primo avvio lo splash non compare più.
"""
import html
import logging

import streamlit as st

from design_tokens import TOKENS

logger = logging.getLogger(__name__)

_READY = False

# Messaggi mostrati in sequenza durante il caricamento (solo visivi: il warm-up è un
# blocco unico, quindi non possiamo sapere con precisione a che punto siamo).
_STEPS = [
    "Carico le librerie di analisi…",
    "Preparo il motore di ricerca semantico…",
    "Carico il modello di embedding (solo al primo avvio)…",
    "Quasi pronto…",
]

_SPLASH_CSS = f"""
<style>
.junto-splash {{
  position: fixed; inset: 0; z-index: 9999;
  display: flex; flex-direction: column; align-items: center; justify-content: center;
  background: {TOKENS["background"]};
  color: {TOKENS["text"]};
  font-family: {TOKENS["font-ui"]};
  text-align: center; padding: {TOKENS["space-4"]};
}}
.junto-splash .logo {{ font-size: 3rem; margin-bottom: {TOKENS["space-2"]}; }}
.junto-splash h1 {{ font-size: 1.75rem; font-weight: 700; margin: 0 0 {TOKENS["space-1"]} 0; }}
.junto-splash .sub {{ color: {TOKENS["text-muted"]}; font-size: 0.95rem; margin-bottom: {TOKENS["space-4"]}; }}
.junto-splash .ring {{
  width: 84px; height: 84px; border-radius: 50%;
  border: 6px solid {TOKENS["surface"]};
  border-top-color: {TOKENS["primary"]};
  animation: junto-spin 1.1s linear infinite;
  margin-bottom: {TOKENS["space-4"]};
}}
.junto-splash .bar {{
  width: min(320px, 80vw); height: 6px; border-radius: 999px;
  background: {TOKENS["surface"]}; overflow: hidden; margin-bottom: {TOKENS["space-3"]};
}}
.junto-splash .bar::after {{
  content: ""; display: block; height: 100%; width: 40%; border-radius: 999px;
  background: {TOKENS["primary"]};
  animation: junto-slide 1.6s ease-in-out infinite;
}}
.junto-splash .steps {{ position: relative; height: 1.6em; width: min(420px, 90vw); }}
.junto-splash .step {{
  position: absolute; inset: 0; opacity: 0; color: {TOKENS["text"]};
  animation: junto-step {4 * 6}s linear infinite;
}}
{"".join(
    f".junto-splash .step:nth-child({i + 1}) {{ animation-delay: {i * 6}s; }}"
    for i in range(len(_STEPS))
)}
.junto-splash .hint {{ color: {TOKENS["text-muted"]}; font-size: 0.8rem; margin-top: {TOKENS["space-4"]}; }}
@keyframes junto-spin {{ to {{ transform: rotate(360deg); }} }}
@keyframes junto-slide {{ 0% {{ transform: translateX(-100%); }} 100% {{ transform: translateX(260%); }} }}
@keyframes junto-step {{
  0% {{ opacity: 0; transform: translateY(6px); }}
  4% {{ opacity: 1; transform: translateY(0); }}
  20% {{ opacity: 1; }}
  25% {{ opacity: 0; }}
  100% {{ opacity: 0; }}
}}
@media (prefers-reduced-motion: reduce) {{
  .junto-splash .ring, .junto-splash .bar::after, .junto-splash .step {{ animation-duration: 0.01s; animation-iteration-count: 1; }}
}}
</style>
"""


def _splash_html() -> str:
    steps = "".join(f'<div class="step">{html.escape(s)}</div>' for s in _STEPS)
    return (
        _SPLASH_CSS
        + '<div class="junto-splash">'
        + '<div class="logo">🔍</div>'
        + "<h1>Sto scaldando i motori…</h1>"
        + '<div class="sub">Junto · il tuo agente di ricerca lavoro</div>'
        + '<div class="ring"></div>'
        + '<div class="bar"></div>'
        + f'<div class="steps">{steps}</div>'
        + '<div class="hint">Di solito basta una volta: dopo il primo avvio si apre subito.</div>'
        + "</div>"
    )


def _warm_up() -> None:
    """Import pesanti + caricamento del modello di embedding (cache locale)."""
    # Import dei moduli che portano torch / sentence-transformers / jobspy
    import ui.pages.digest  # noqa: F401
    from ingestion.embedder import _get_model

    _get_model()


def ensure_ready() -> bool:
    """
    Mostra lo splash finché il warm-up non termina. Restituisce True quando l'app è pronta.
    Dopo il primo avvio riparte subito (nessuno splash).
    """
    global _READY
    if _READY:
        return True

    placeholder = st.empty()
    placeholder.markdown(_splash_html(), unsafe_allow_html=True)
    try:
        _warm_up()
    except Exception as exc:  # noqa: BLE001 - mostriamo l'errore invece di una pagina bianca
        logger.error("Warm-up failed", exc_info=True)
        placeholder.empty()
        st.error(
            "Non sono riuscito a caricare i componenti di Junto: "
            f"{exc}. Controlla l'installazione delle dipendenze e riavvia l'app."
        )
        st.stop()
    placeholder.empty()
    _READY = True
    return True
