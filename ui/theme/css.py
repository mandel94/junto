"""
Genera il CSS del tema a partire dai token (ui/theme/tokens.py).

- Le variabili CSS (--background, --primary, …) sono definite una volta in :root.
- Gli stili dei componenti usano SOLO le variabili, mai colori espliciti: cambiare
  tema non richiede di toccare questo file.
"""
import streamlit as st

from app_config import load_settings
from ui.theme.loader import build_vision_css, is_vision_pack, resolve_active_theme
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


def _glass_variables(theme_name: str | None, theme: dict) -> str:
    is_glass = theme_name == "frosted_glass"
    if is_glass:
        extra = {
            "glass-bg": "rgba(255, 255, 255, 0.76)",
            "glass-bg-strong": "rgba(255, 255, 255, 0.86)",
            "glass-bg-subtle": "rgba(255, 255, 255, 0.58)",
            "glass-border-light": "rgba(255, 255, 255, 0.85)",
            "glass-border-outer": "rgba(148, 163, 184, 0.25)",
            "glass-blur": "14px",
            "glass-blur-sidebar": "16px",
            "glass-shadow": "0 8px 28px rgba(15, 23, 42, 0.06), 0 1px 2px rgba(15, 23, 42, 0.04)",
            "glass-radius": "16px",
            "text-primary": "#111827",
            "text-secondary": "#374151",
            "progress-track": "#CBD5E1",
            "progress-track-border": "#64748B",
            "progress-fill": "linear-gradient(90deg, #2563EB 0%, #1D4ED8 100%)",
            "mesh-bg": (
                "radial-gradient(circle at 12% 18%, rgba(219, 234, 254, 0.85) 0%, transparent 45%), "
                "radial-gradient(circle at 86% 14%, rgba(237, 233, 254, 0.75) 0%, transparent 42%), "
                "radial-gradient(circle at 78% 84%, rgba(252, 231, 243, 0.75) 0%, transparent 46%), "
                "linear-gradient(135deg, #F4F7FC 0%, #EEF2FF 55%, #F8FAFC 100%)"
            ),
        }
    else:
        is_dark = theme.get("base") == "dark"
        extra = {
            "glass-bg": theme["colors"]["surface"],
            "glass-bg-strong": theme["colors"]["surface"],
            "glass-bg-subtle": theme["colors"]["surface_muted"],
            "glass-border-light": theme["colors"]["border"],
            "glass-border-outer": theme["colors"]["border"],
            "glass-blur": "0px",
            "glass-blur-sidebar": "0px",
            "glass-shadow": SHARED["shadow_card"],
            "glass-radius": SHARED["radius_lg"],
            "text-primary": theme["colors"]["text"],
            "text-secondary": theme["colors"]["text_muted"],
            "progress-track": "rgba(255, 255, 255, 0.16)" if is_dark else "rgba(11, 27, 58, 0.14)",
            "progress-track-border": theme["colors"]["text_muted"],
            "progress-fill": theme["colors"]["primary"],
            "mesh-bg": theme["colors"]["background"],
        }
    return "\n".join(f"  --{k}: {v};" for k, v in extra.items())


def build_css(theme_name: str | None) -> str:
    if is_vision_pack(theme_name):
        return build_vision_css(str(theme_name))
    theme = get_theme(theme_name)
    return f"""
<style>
@import url('{_FONTS_URL}');

:root {{
{_variables(theme)}
{_glass_variables(theme_name, theme)}
}}

/* ── base ─────────────────────────────────────────────── */
html, body, .stApp {{
  font-family: var(--font-body) !important;
  color: var(--text-primary) !important;
  background-color: var(--background) !important;
}}
[data-testid="stAppViewContainer"] {{
  background: var(--mesh-bg) !important;
  background-attachment: fixed !important;
}}
[data-testid="stHeader"] {{
  background: transparent !important;
}}
[data-testid="stSidebar"] > div:first-child {{
  background: var(--glass-bg-strong) !important;
  backdrop-filter: blur(var(--glass-blur-sidebar));
  -webkit-backdrop-filter: blur(var(--glass-blur-sidebar));
  border-right: 1px solid var(--glass-border-outer) !important;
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
[data-testid="stCaptionContainer"], [data-testid="stCaptionContainer"] * {{
  color: var(--text-secondary) !important;
  opacity: 1 !important;
}}
[data-testid="stMarkdownContainer"] p, [data-testid="stMarkdownContainer"] li {{
  font-size: 1rem;
  line-height: 1.6;
}}
:focus-visible {{
  outline: 2px solid var(--focus) !important;
  outline-offset: 2px;
}}

/* ── widget BaseWeb (multiselect, selectbox, input, textarea, tab) ── */
/* Sposta il focus ring dal combobox/input interno al contenitore esterno BaseWeb,
   evitando riquadri sovrapposti al testo o tagliati da overflow:hidden. */
[data-baseweb="select"] input:focus-visible,
[data-baseweb="input"] input:focus-visible,
[data-baseweb="base-input"] input:focus-visible,
[data-baseweb="textarea"] textarea:focus-visible,
[data-baseweb="base-input"] textarea:focus-visible {{
  outline: none !important;
  outline-offset: 0 !important;
}}
[data-baseweb="select"]:has(:focus-visible) > div,
[data-baseweb="input"]:has(:focus-visible),
[data-baseweb="textarea"]:has(:focus-visible) {{
  outline: 2px solid var(--focus) !important;
  outline-offset: 2px !important;
}}
[data-testid="stMultiSelect"] [data-baseweb="select"],
[data-testid="stSelectbox"] [data-baseweb="select"],
[data-testid="stTextInput"] [data-baseweb="input"],
[data-testid="stNumberInput"] [data-baseweb="input"],
[data-testid="stTextArea"] [data-baseweb="textarea"] {{
  overflow: visible !important;
}}
/* Multiselect: crescita verticale naturale senza tagliare chip a meta' e senza troncamento precoce a 128px */
[data-testid="stMultiSelect"] [data-baseweb="select"] > div {{
  max-height: none !important;
  height: auto !important;
}}
[data-testid="stMultiSelect"] [data-baseweb="select"] > div > div:first-child {{
  max-height: none !important;
  min-width: 0 !important;
  flex: 1 1 0% !important;
  overflow: hidden !important;
  flex-wrap: wrap !important;
  row-gap: 4px !important;
  column-gap: 4px !important;
  padding-top: 4px !important;
  padding-bottom: 4px !important;
}}
[data-testid="stMultiSelect"] [data-baseweb="tag"] {{
  max-width: 100% !important;
  min-width: 0 !important;
  margin: 0 !important;
}}
[data-testid="stMultiSelect"] [data-baseweb="tag"] span[title] {{
  max-width: 100% !important;
  min-width: 0 !important;
  overflow: hidden !important;
  text-overflow: ellipsis !important;
}}
/* Tab: spazio sufficiente nel tab-list per non tagliare il focus ring da tastiera */
[data-testid="stTabs"] [data-baseweb="tab-list"] {{
  padding: 4px 4px 2px 4px !important;
  gap: var(--space-3) !important;
}}
[data-testid="stTabs"] [data-testid="stTab"]:focus-visible {{
  outline: 2px solid var(--focus) !important;
  outline-offset: 1px !important;
  border-radius: var(--radius-sm) !important;
}}

/* ── progress bar e box contatore digest ─────────────── */
.st-key-digest_progress_box {{
  background: var(--glass-bg);
  backdrop-filter: blur(var(--glass-blur));
  -webkit-backdrop-filter: blur(var(--glass-blur));
  border: 1px solid var(--glass-border-outer);
  border-radius: var(--glass-radius);
  box-shadow: inset 0 1px 0 0 var(--glass-border-light), var(--glass-shadow);
  padding: var(--space-3) var(--space-4);
  margin: 0 0 var(--space-3) 0;
  gap: var(--space-2) !important;
}}
.st-key-digest_progress_box [data-testid="stCaptionContainer"],
.st-key-digest_progress_box [data-testid="stCaptionContainer"] * {{
  color: var(--text-secondary) !important;
  opacity: 1 !important;
}}
.st-key-digest_progress_box [data-testid="stCaptionContainer"] p {{
  font-size: 0.9rem !important;
  font-weight: 500 !important;
  line-height: 1.45 !important;
  margin: 0 !important;
}}
[data-testid="stProgress"] [data-testid="stWidgetLabel"] p,
[data-testid="stProgress"] [data-testid="stMarkdownContainer"] p {{
  color: var(--text-primary) !important;
  font-weight: 600 !important;
  opacity: 1 !important;
}}
[data-testid="stProgress"] [data-testid="stProgressBarTrack"] {{
  background: var(--progress-track) !important;
  border: 1px solid var(--progress-track-border) !important;
  border-radius: var(--radius-pill) !important;
  height: 10px !important;
  overflow: hidden !important;
  box-shadow: inset 0 1px 2px rgba(15, 23, 42, 0.08);
}}
[data-testid="stProgress"] [data-testid="stProgressBarTrack"] > div {{
  background: var(--progress-fill) !important;
  border-radius: var(--radius-pill) !important;
  height: 100% !important;
  transition: transform var(--motion-base) ease;
}}

/* ── animazioni e card ───────────────────────────────── */
@keyframes juntoFadeSlideIn {{
  from {{
    opacity: 0;
    transform: translateY(6px);
  }}
  to {{
    opacity: 1;
    transform: translateY(0);
  }}
}}
[data-testid="stVerticalBlockBorderWrapper"] > div {{
  background: var(--glass-bg) !important;
  backdrop-filter: blur(var(--glass-blur));
  -webkit-backdrop-filter: blur(var(--glass-blur));
  border: 1px solid var(--glass-border-outer) !important;
  border-radius: var(--glass-radius) !important;
  box-shadow: inset 0 1px 0 0 var(--glass-border-light), var(--glass-shadow) !important;
  transition: transform var(--motion-base) ease, box-shadow var(--motion-base) ease;
  animation: juntoFadeSlideIn var(--motion-base) ease-out both;
}}
[data-testid="stVerticalBlockBorderWrapper"] > div:hover {{
  transform: translateY(-1px);
}}
[data-testid="stMetric"] {{
  background: var(--glass-bg) !important;
  backdrop-filter: blur(var(--glass-blur));
  -webkit-backdrop-filter: blur(var(--glass-blur));
  border: 1px solid var(--glass-border-outer);
  border-radius: var(--glass-radius);
  box-shadow: inset 0 1px 0 0 var(--glass-border-light), var(--glass-shadow);
  padding: var(--space-3) var(--space-4);
  animation: juntoFadeSlideIn var(--motion-base) ease-out both;
}}
.junto-empty-state {{
  background: var(--glass-bg);
  backdrop-filter: blur(var(--glass-blur));
  -webkit-backdrop-filter: blur(var(--glass-blur));
  border: 1px solid var(--glass-border-outer);
  border-radius: var(--glass-radius);
  box-shadow: inset 0 1px 0 0 var(--glass-border-light), var(--glass-shadow);
  padding: var(--space-5) var(--space-4);
  text-align: center;
  margin: var(--space-3) 0;
  animation: juntoFadeSlideIn var(--motion-base) ease-out both;
}}
.junto-empty-icon {{
  width: 56px;
  height: 56px;
  border-radius: 50%;
  margin: 0 auto var(--space-3) auto;
  display: flex;
  align-items: center;
  justify-content: center;
  background: var(--action-soft);
  color: var(--action);
  font-size: 1.6rem;
  border: 1px solid var(--glass-border-light);
}}
.junto-empty-title {{
  font-family: var(--font-display);
  font-size: 1.25rem;
  font-weight: 700;
  color: var(--text-primary);
  margin-bottom: var(--space-1);
}}
.junto-empty-desc {{
  color: var(--text-secondary);
  font-size: 0.96rem;
  line-height: 1.5;
  max-width: 520px;
  margin: 0 auto;
}}
@supports not ((backdrop-filter: blur(1px)) or (-webkit-backdrop-filter: blur(1px))) {{
  [data-testid="stVerticalBlockBorderWrapper"] > div,
  [data-testid="stMetric"] {{
    background: rgba(255, 255, 255, 0.95) !important;
  }}
  [data-testid="stSidebar"] > div:first-child {{
    background: rgba(255, 255, 255, 0.97) !important;
  }}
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
.junto-job-desc {{
  color: var(--text);
  font-size: 0.94rem;
  line-height: 1.6;
  overflow-wrap: anywhere;
}}
.junto-job-desc p {{
  margin: 0 0 0.75rem 0;
  line-height: 1.6;
}}
.junto-job-desc p:last-child,
.junto-job-desc ul:last-child,
.junto-job-desc ol:last-child {{
  margin-bottom: 0;
}}
.junto-job-desc h4.junto-desc-heading {{
  color: var(--text);
  font-size: 0.98rem;
  font-weight: 700;
  line-height: 1.35;
  margin: 1rem 0 0.45rem 0;
}}
.junto-job-desc h4.junto-desc-heading:first-child {{
  margin-top: 0;
}}
.junto-job-desc ul,
.junto-job-desc ol {{
  margin: 0.35rem 0 0.85rem 0;
  padding-left: 1.35rem;
}}
.junto-job-desc li {{
  margin-bottom: 0.35rem;
  line-height: 1.55;
}}
.junto-job-desc a {{
  color: var(--action);
  text-decoration: underline;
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
  text-align: center; font-weight: 700; font-size: 1.05rem; line-height: 1.25; color: var(--text);
  margin-bottom: var(--space-1);
  /* altezza minima uniforme anche per nomi su 2-3 righe */
  min-height: 3.6em; display: flex; align-items: center; justify-content: center;
}}
[data-testid="stVerticalBlockBorderWrapper"] > div > [data-testid="stVerticalBlock"] {{
  justify-content: space-between;
}}
[data-testid="stMetricValue"], [data-testid="stMetricValue"] > div {{
  font-size: 1.9rem !important;
  font-weight: 700 !important;
  color: var(--text) !important;
  line-height: 1.15 !important;
}}

/* ── modalità demo (callout frosted glass WCAG AA) ──── */
.junto-demo-callout {{
  background: var(--glass-bg-strong);
  backdrop-filter: blur(var(--glass-blur));
  -webkit-backdrop-filter: blur(var(--glass-blur));
  border: 1px solid var(--glass-border-outer);
  border-left: 4px solid var(--action);
  border-radius: var(--glass-radius);
  box-shadow: inset 0 1px 0 0 var(--glass-border-light), var(--glass-shadow);
  padding: var(--space-3) var(--space-4);
  margin: var(--space-2) 0 var(--space-3) 0;
  color: var(--text);
}}
.junto-demo-callout--warn {{
  border-left-color: var(--primary);
}}
.junto-demo-callout-head {{
  display: flex;
  flex-wrap: wrap;
  align-items: center;
  gap: var(--space-2);
  margin-bottom: var(--space-1);
}}
.junto-demo-callout-title {{
  font-family: var(--font-display);
  font-weight: 700;
  font-size: 0.98rem;
  color: var(--text);
}}
.junto-demo-callout p {{
  margin: var(--space-1) 0 0 0;
  font-size: 0.94rem;
  line-height: 1.55;
  color: var(--text);
}}
.junto-demo-pill {{
  display: inline-block;
  background: var(--action-soft);
  color: var(--action);
  border-radius: var(--radius-pill);
  padding: 2px 10px;
  font-size: 0.72rem;
  font-weight: 700;
  letter-spacing: 0.04em;
  text-transform: uppercase;
  white-space: nowrap;
}}
.junto-demo-pill--warn {{
  background: var(--primary);
  color: var(--primary-text);
}}
.junto-demo-sidebar {{
  background: var(--glass-bg);
  border: 1px solid var(--glass-border-outer);
  border-left: 3px solid var(--action);
  border-radius: var(--radius-md);
  padding: var(--space-2) var(--space-3);
  margin: var(--space-2) 0;
  color: var(--text);
}}
.junto-demo-sidebar p {{
  margin: var(--space-1) 0 0 0;
  font-size: 0.84rem;
  line-height: 1.45;
  color: var(--text-muted);
}}

/* ── bottoni nativi di Streamlit (solo forma, i colori vengono da config.toml) ── */
[data-testid="stBaseButton-secondary"], [data-testid="stBaseButton-primary"] {{
  border-radius: var(--radius-md) !important;
  transition: transform var(--motion-fast) ease, box-shadow var(--motion-fast) ease, filter var(--motion-fast) ease;
}}
[data-testid="stBaseButton-secondary"]:hover, [data-testid="stBaseButton-primary"]:hover {{
  transform: translateY(-1px);
  box-shadow: 0 4px 12px rgba(15, 23, 42, 0.08);
}}
[data-testid="stBaseButton-secondary"]:active, [data-testid="stBaseButton-primary"]:active {{
  transform: translateY(0) scale(0.98);
}}

/* ── accessibilità ───────────────────────────────────── */
@media (prefers-reduced-motion: reduce) {{
  *, *::before, *::after {{
    transition: none !important;
    animation: none !important;
    animation-duration: 0.01ms !important;
  }}
}}
</style>
"""


def inject_theme_css() -> None:
    """Inietta il CSS del tema scelto (env JUNTO_THEME o settings.yaml ui.theme). Una volta per run."""
    theme_name = resolve_active_theme()
    st.markdown(build_css(theme_name), unsafe_allow_html=True)
