"""
Genera il CSS del tema a partire dai token (ui/theme/tokens.py).

- Le variabili CSS (--background, --primary, …) sono definite una volta in :root.
- Gli stili dei componenti usano SOLO le variabili, mai colori espliciti: cambiare
  tema non richiede di toccare questo file.
"""
import streamlit as st

from app_config import load_settings
from ui.theme.tokens import SHARED, get_theme

_FONTS_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=Space+Grotesk:wght@500;700&"
    "family=Inter:wght@400;500;600;700&"
    "family=JetBrains+Mono:wght@400;500;700&display=swap"
)


def _variables(theme: dict) -> str:
    lines = [f"  --{k.replace('_', '-')}: {v};" for k, v in theme["colors"].items()]
    lines += [f"  --{k.replace('_', '-')}: {v};" for k, v in SHARED.items()]
    return "\n".join(lines)


def build_css(theme_name: str | None) -> str:
    theme = get_theme(theme_name)
    return f"""
<style>
@import url('{_FONTS_URL}');

:root {{
{_variables(theme)}
}}

/* ── base ─────────────────────────────────────────────── */
html, body, .stApp {{
  font-family: var(--font-body) !important;
  color: var(--text) !important;
  background-color: var(--background) !important;
}}
h1, h2, h3, .junto-card-title {{
  font-family: var(--font-display) !important;
  letter-spacing: -0.01em;
}}
[data-testid="stMetricValue"] {{
  font-family: var(--font-mono) !important;
}}
/* testo di lettura: stesso font del tema, 16px (Streamlit usa 14px di default) */
[data-testid="stMarkdownContainer"], [data-testid="stCaptionContainer"],
[data-testid="stWidgetLabel"], button {{
  font-family: var(--font-body) !important;
}}
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {{
  font-size: 1rem;
  line-height: 1.6;
}}
:focus-visible {{
  outline: 2px solid var(--focus) !important;
  outline-offset: 2px;
}}

/* ── card ─────────────────────────────────────────────── */
[data-testid="stVerticalBlockBorderWrapper"] > div {{
  background: var(--surface);
  border-radius: var(--radius-lg) !important;
  box-shadow: var(--shadow-card);
}}
.junto-card-title {{
  font-weight: 700;
  font-size: 1.35rem;
  color: var(--text);
  margin: 0;
  line-height: 1.25;
}}
.junto-meta {{
  color: var(--text-muted);
  font-size: 0.92rem;
  margin-top: var(--space-1);
}}
.junto-section-title {{
  color: var(--text-muted);
  font-size: 0.78rem;
  font-weight: 600;
  text-transform: uppercase;
  letter-spacing: 0.06em;
  margin: var(--space-2) 0 var(--space-1) 0;
}}
.junto-keypoints {{
  padding-left: var(--space-4);
  line-height: 1.6;
  margin: var(--space-1) 0 var(--space-3) 0;
}}
.junto-keypoints li {{
  margin-bottom: var(--space-1);
}}

/* ── badge e chip ─────────────────────────────────────── */
.junto-badge, .junto-chip {{
  display: inline-block;
  border-radius: var(--radius-pill);
  padding: 2px 10px;
  margin: 2px 4px 2px 0;
  font-size: 0.8rem;
  font-weight: 600;
  line-height: 1.6;
  white-space: nowrap;
}}
.junto-badge--top {{
  background: var(--primary);
  color: var(--primary-text);
}}
.junto-badge--mid {{
  background: var(--action-soft);
  color: var(--action);
}}
.junto-badge--muted {{
  background: var(--surface-muted);
  color: var(--text-muted);
  border: 1px solid var(--border);
}}
.junto-chip {{
  background: var(--surface-muted);
  color: var(--text);
  border: 1px solid var(--border);
  font-weight: 500;
}}
.junto-brand {{
  font-family: var(--font-display); font-size: 1.5rem; font-weight: 700;
  color: var(--text); margin: 0 0 var(--space-1) 0;
}}
.junto-badge-caption {{
  color: var(--text-muted);
  font-size: 0.72rem;
  margin-top: 2px;
}}

/* ── schermata selezione profilo ─────────────────────── */
.junto-gate-title {{
  font-family: var(--font-display); font-size: 2rem; font-weight: 700;
  text-align: center; margin: var(--space-4) 0 var(--space-1) 0; color: var(--text);
}}
.junto-gate-sub {{
  text-align: center; color: var(--text-muted); margin-bottom: var(--space-4);
}}
.junto-avatar {{
  width: 72px; height: 72px; border-radius: 50%; margin: var(--space-2) auto var(--space-2) auto;
  display: flex; align-items: center; justify-content: center;
  background: var(--primary); color: var(--primary-text);
  font-family: var(--font-display); font-size: 1.5rem; font-weight: 700;
}}
.junto-avatar--add {{
  background: var(--surface-muted); color: var(--action);
  border: 2px dashed var(--border); font-size: 2rem;
}}
.junto-gate-name {{
  text-align: center; font-weight: 700; font-size: 1.05rem; color: var(--text);
  margin-bottom: var(--space-1);
  /* due righe di altezza minima: le card con nome su una riga restano allineate a quelle con nome su due */
  min-height: 2.6em; display: flex; align-items: center; justify-content: center;
}}

/* ── bottoni nativi di Streamlit (solo forma, i colori vengono da config.toml) ── */
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-primary"] {{
  border-radius: var(--radius-md) !important;
  transition: transform var(--motion-fast) ease, filter var(--motion-fast) ease;
}}
[data-testid="stBaseButton-secondary"]:hover, [data-testid="stBaseButton-primary"]:hover {{
  transform: translateY(-1px);
}}

/* ── accessibilità ───────────────────────────────────── */
@media (prefers-reduced-motion: reduce) {{
  * {{ transition: none !important; animation-duration: 0.01ms !important; }}
}}
</style>
"""


def inject_theme_css() -> None:
    """Inietta il CSS del tema scelto in settings.yaml (ui.theme). Una volta per run."""
    theme_name = load_settings().get("ui", {}).get("theme")
    st.markdown(build_css(theme_name), unsafe_allow_html=True)
