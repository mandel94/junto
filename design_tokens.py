"""
Design tokens centralizzati per Junto.

Questo modulo è la singola fonte di verità per i colori, i font e i
raggi del design system. Viene usato da `ui/app.py` (inject_theme_css)
per iniettare le variabili CSS a runtime e può essere importato da
qualsiasi modulo UI che debba referenziare un token in Python.

Non contiene logica di business: è solo data + un helper di rendering
CSS.  L'iniezione viene chiamata una sola volta per run, subito dopo
`st.set_page_config`.
"""
from __future__ import annotations

import streamlit as st

# ─── token ───────────────────────────────────────────────────────────────────

TOKENS = {
    # superfici
    "background": "#131722",
    "surface": "#1b1f2b",
    # accenti
    "primary": "#00c896",          # match score alto (>=80%)
    "warning": "#f0a860",          # match score medio (50-79%)
    "muted": "#3a3f4b",           # match score basso (<50%) / grigio
    # testo
    "text": "#f0f0f0",
    "text-muted": "#9aa0ab",
    # font
    "font-ui": "'Inter', -apple-system, 'Segoe UI', Roboto, sans-serif",
    "font-mono": "'JetBrains Mono', 'SFMono-Regular', Consolas, monospace",
    # raggi
    "radius-card": "12px",
    "radius-pill": "999px",
    # spacing scale
    "space-1": "4px",
    "space-2": "8px",
    "space-3": "16px",
    "space-4": "24px",
    "space-5": "32px",
}

# Threshold del match score (%).  Usati anche da job_card.py.
SCORE_THRESHOLDS = {
    "high": 80,   # >= 80  -> primary
    "mid": 50,    # 50-79  -> warning
                 # < 50   -> muted
}

# ─── helper CSS ──────────────────────────────────────────────────────────────

_CSS_TEMPLATE = """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&family=JetBrains+Mono:wght@400;500;700&display=swap');

:root {
  --junto-bg: {background};
  --junto-surface: {surface};
  --junto-primary: {primary};
  --junto-warning: {warning};
  --junto-muted: {muted};
  --junto-text: {text};
  --junto-text-muted: {text-muted};
  --junto-font-ui: {font-ui};
  --junto-font-mono: {font-mono};
  --junto-radius-card: {radius-card};
  --junto-radius-pill: {radius-pill};
  --junto-space-1: {space-1};
  --junto-space-2: {space-2};
  --junto-space-3: {space-3};
  --junto-space-4: {space-4};
  --junto-space-5: {space-5};
}

/* Font globale UI */
html, body, .stApp {{
  font-family: var(--junto-font-ui) !important;
  color: var(--junto-text) !important;
}}

/* Numeri/metriche in font mono */
.stMetric, .stMetricValue, [data-testid="stMetricValue"] {{
  font-family: var(--junto-font-mono) !important;
}}

/* Card container stile design system.
   Useremo st.container(key="junto-card-*") + override qui sotto. */
.junto-card {{
  background: var(--junto-surface) !important;
  border-radius: var(--junto-radius-card) !important;
  border: 1px solid rgba(154, 160, 171, 0.12) !important;
  padding: var(--junto-space-3) var(--junto-space-4) !important;
  margin-bottom: var(--junto-space-3) !important;
}}

/* Caption secondaria (riga 2 card) */
.junto-meta {{
  color: var(--junto-text-muted) !important;
  font-size: 0.9rem !important;
}}

/* Titolo card (riga 1) */
.junto-card-title {{
  font-weight: 700 !important;
  font-size: 1.35rem !important;
  color: var(--junto-text) !important;
  margin: 0 !important;
}}

/* Intestazione sezione descrizione (Variant A / B) */
.junto-section-title {{
  color: var(--junto-text-muted) !important;
  font-size: 0.8rem !important;
  font-weight: 600 !important;
  text-transform: uppercase;
  letter-spacing: 0.05em;
  margin: var(--junto-space-2) 0 var(--junto-space-1) 0 !important;
}}

/* Bullet list key points (Variant A) */
.junto-keypoints {{
  margin: var(--junto-space-1) 0 var(--junto-space-3) 0 !important;
  padding-left: var(--junto-space-4) !important;
  color: var(--junto-text) !important;
  line-height: 1.6 !important;
}}

.junto-keypoints li {{
  margin-bottom: var(--junto-space-1) !important;
}}

/* Frase evidenziata (Variant B) */
.junto-highlight {{
  background: rgba(0, 200, 150, 0.22) !important;
  color: var(--junto-text) !important;
  padding: 0 2px !important;
  border-radius: 3px !important;
}}
</style>
"""


def _build_css() -> str:
    """Ritorna il blocco <style> con i token interpolati."""
    fmt = {k: v for k, v in TOKENS.items()}
    # i valori letterali non contengono parentesi graffe, quindi un format
    # sicuro è la sostituzione manuale per evitare conflitto con le graffe
    # del CSS stesso (qui usiamo replace perché TOKENS non ha graffe).
    out = _CSS_TEMPLATE
    for k, v in fmt.items():
        out = out.replace("{" + k + "}", v)
    return out


def inject_theme_css() -> None:
    """Inietta il <style> con i design token. Da chiamare una sola volta per run."""
    st.markdown(_build_css(), unsafe_allow_html=True)


def top_share_variant(top_share_pct: float) -> str:
    """
    Colore del badge "Top X%" (X = percentuale di annunci in attesa che stanno sopra).
    Più piccolo X, migliore il match.
    """
    if top_share_pct <= 10:
        return "primary"
    if top_share_pct <= 30:
        return "warning"
    return "muted"


def score_variant(score_pct: float) -> str:
    """
    Mapping percentuale score -> variante colore badge.
    
    >>> score_variant(85)
    'primary'
    >>> score_variant(65)
    'warning'
    >>> score_variant(30)
    'muted'
    """
    if score_pct >= SCORE_THRESHOLDS["high"]:
        return "primary"
    if score_pct >= SCORE_THRESHOLDS["mid"]:
        return "warning"
    return "muted"