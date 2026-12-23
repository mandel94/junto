"""
Compilatore e loader dinamico dei Design Vision Pack (`ui/themes/<visione>/`).

Responsabilità:
  1. Risolvere la visione attiva (parametro esplicito -> env `JUNTO_THEME` -> `config/settings.yaml` -> `aurora-glass`).
  2. Compilare `tokens.json` in variabili CSS `:root` (token esatti + alias semantici Junto).
  3. Unire le variabili `:root` con `overrides.css` della visione.
  4. Esporre la configurazione Plotly derivata dagli stessi token (`get_plotly_theme`).
"""
from __future__ import annotations

import os
from typing import Any

from app_config import load_settings
from ui.themes.registry import (
    list_visions,
    load_vision_manifest,
    load_vision_overrides_css,
    load_vision_tokens,
)

DEFAULT_VISION = "aurora-glass"

_INTER_FONTS_URL = (
    "https://fonts.googleapis.com/css2?"
    "family=Inter:wght@400;500;600;700&display=swap"
)


def is_vision_pack(theme_name: str | None) -> bool:
    """True se `theme_name` corrisponde a una cartella Vision Pack valida in `ui/themes/`."""
    return bool(theme_name and theme_name in list_visions())


def resolve_active_theme(explicit: str | None = None) -> str:
    """Risolve il tema attivo con precedenza: argomento -> env JUNTO_THEME -> settings.yaml -> default."""
    if explicit:
        return explicit
    env_theme = os.environ.get("JUNTO_THEME", "").strip()
    if env_theme:
        return env_theme
    try:
        cfg_theme = load_settings().get("ui", {}).get("theme")
        if cfg_theme:
            return str(cfg_theme).strip()
    except Exception:  # noqa: BLE001
        pass
    return DEFAULT_VISION


def extract_semantic_colors(tokens_doc: dict[str, Any]) -> dict[str, str]:
    """Mappa `tokens.json` alle chiavi semantiche `#RRGGBB` richieste da `ui/theme/tokens.py`."""
    c = tokens_doc["tokens"]["colors"]
    return {
        "background": c["background"]["base"],
        "surface": "#FFFFFF",
        "surface_muted": c["background"]["fallback"],
        "border": c["brand"]["primary_border"],
        "text": c["text"]["primary"],
        "text_muted": c["text"]["muted"],
        "primary": c["brand"]["primary"],
        "primary_text": c["text"]["inverse"],
        "action": c["brand"]["primary_hover"],
        "action_text": c["text"]["inverse"],
        "action_soft": c["brand"]["primary_light"],
        "success": c["status"]["success_text"],
        "success_soft": "#F0FDF4",
        "destructive": "#B91C1C",
        "destructive_soft": "#FEE2E2",
        "focus": c["brand"]["primary"],
    }


def compile_tokens_to_css_vars(tokens_doc: dict[str, Any]) -> dict[str, str]:
    """Compila ogni sezione di `tokens.json` in un dizionario ordinato di variabili CSS `--*`."""
    t = tokens_doc["tokens"]
    colors = t["colors"]
    typo = t["typography"]
    geom = t["geometry"]
    shadows = t["shadows"]
    motion = t["motion"]

    vars_map: dict[str, str] = {}

    # 1. Token esatti dal contratto simbolico `tokens.json`
    for k, v in colors["background"].items():
        vars_map[f"bg-{k.replace('_', '-')}"] = str(v)
    for k, v in colors["glass"].items():
        vars_map[f"glass-{k.replace('_', '-')}"] = str(v)
    for k, v in colors["brand"].items():
        vars_map[f"brand-{k.replace('_', '-')}"] = str(v)
    for k, v in colors["status"].items():
        vars_map[f"status-{k.replace('_', '-')}"] = str(v)
    for k, v in colors["text"].items():
        vars_map[f"text-{k.replace('_', '-')}"] = str(v)
    for k, v in colors["interactive"].items():
        vars_map[f"interactive-{k.replace('_', '-')}"] = str(v)

    vars_map["font-family"] = str(typo["font_family"])
    for k, v in typo["size"].items():
        vars_map[f"font-size-{k.replace('_', '-')}"] = str(v)
    for k, v in typo["weight"].items():
        vars_map[f"font-weight-{k.replace('_', '-')}"] = str(v)
    for k, v in typo["line_height"].items():
        vars_map[f"line-height-{k.replace('_', '-')}"] = str(v)

    for k, v in geom["radius"].items():
        vars_map[f"radius-{k.replace('_', '-')}"] = str(v)
    for k, v in geom["padding"].items():
        vars_map[f"padding-{k.replace('_', '-')}"] = str(v)
    for k, v in geom["progress_bar"].items():
        vars_map[f"progress-{k.replace('_', '-')}"] = str(v)

    for k, v in shadows.items():
        vars_map[f"shadow-{k.replace('_', '-')}"] = str(v)
    for k, v in motion.items():
        vars_map[f"motion-{k.replace('_', '-')}"] = str(v)

    # 2. Alias semantici Junto (compatibilità con tutti i componenti esistenti e test)
    semantic = extract_semantic_colors(tokens_doc)
    for k, v in semantic.items():
        vars_map[k.replace("_", "-")] = v

    vars_map["glass-bg"] = colors["glass"]["bg_default"]
    vars_map["glass-border-light"] = colors["glass"]["border_inner"]
    vars_map["glass-blur"] = colors["glass"]["blur_radius"]
    vars_map["glass-blur-sidebar"] = colors["glass"]["blur_radius"]
    vars_map["glass-shadow"] = shadows["soft"]
    vars_map["glass-radius"] = geom["radius"]["card"]
    vars_map["mesh-bg"] = colors["background"]["mesh"]

    vars_map["font-display"] = str(typo["font_family"])
    vars_map["font-body"] = str(typo["font_family"])
    vars_map["font-mono"] = "'JetBrains Mono', 'SFMono-Regular', Consolas, monospace"
    vars_map["radius-sm"] = geom["radius"]["input"]
    vars_map["radius-md"] = geom["radius"]["card"]
    vars_map["radius-lg"] = geom["radius"]["card"]
    vars_map["radius-pill"] = geom["radius"]["badge"]
    vars_map["space-1"] = "4px"
    vars_map["space-2"] = "8px"
    vars_map["space-3"] = "16px"
    vars_map["space-4"] = "24px"
    vars_map["space-5"] = "32px"

    # 3. Superfici derivate e gradienti (centralizzati in :root -> zero hex in overrides.css)
    p = colors["brand"]["primary"]
    a = colors["brand"]["accent"]
    vars_map["ag-badge-top-bg"] = f"linear-gradient(135deg, {p} 0%, {a} 100%)"
    vars_map["ag-progress-segment-empty"] = "rgba(148, 163, 184, 0.28)"
    vars_map["ag-progress-segment-done"] = p
    vars_map["ag-progress-model-fill"] = f"linear-gradient(90deg, {p} 0%, {a} 100%)"
    vars_map["ag-avatar-grad-0"] = f"linear-gradient(135deg, {p} 0%, #7C3AED 100%)"
    vars_map["ag-avatar-grad-1"] = "linear-gradient(135deg, #3B82F6 0%, #06B6D4 100%)"
    vars_map["ag-avatar-grad-2"] = f"linear-gradient(135deg, {a} 0%, #818CF8 100%)"
    vars_map["ag-avatar-ring"] = "rgba(99, 102, 241, 0.24)"
    vars_map["ag-divider"] = "rgba(148, 163, 184, 0.18)"
    vars_map["ag-nav-active-bg"] = "rgba(219, 234, 254, 0.65)"
    vars_map["ag-nav-hover-bg"] = "rgba(239, 246, 255, 0.68)"
    vars_map["ag-expander-bg"] = "rgba(241, 245, 249, 0.62)"
    vars_map["ag-btn-disabled-bg"] = "rgba(241, 245, 249, 0.72)"
    vars_map["ag-btn-disabled-border"] = "rgba(148, 163, 184, 0.28)"
    vars_map["ag-glass-fallback"] = "rgba(255, 255, 255, 0.95)"
    vars_map["ag-sidebar-fallback"] = "rgba(255, 255, 255, 0.97)"
    vars_map["ag-tag-bg"] = colors["brand"]["primary_light"]
    vars_map["ag-tag-border"] = colors["brand"]["primary_border"]
    vars_map["ag-tag-text"] = colors["brand"]["primary_hover"]

    return vars_map


def build_vision_css(name: str) -> str:
    """Genera il blocco `<style>` completo per un Vision Pack (`:root` + `overrides.css`)."""
    tokens_doc = load_vision_tokens(name)
    overrides = load_vision_overrides_css(name)
    css_vars = compile_tokens_to_css_vars(tokens_doc)
    vars_block = "\n".join(f"  --{k}: {v};" for k, v in css_vars.items())
    return (
        "<style>\n"
        f"@import url('{_INTER_FONTS_URL}');\n\n"
        ":root {\n"
        f"{vars_block}\n"
        "}\n\n"
        f"{overrides.strip()}\n"
        "</style>\n"
    )


def get_plotly_theme(theme_name: str | None = None) -> dict[str, Any]:
    """
    Restituisce layout, stili assi e palette Plotly coerenti con la visione attiva.
    Sfondo trasparente (`rgba(0,0,0,0)`) per integrarsi nelle card frosted glass.
    """
    resolved = resolve_active_theme(theme_name)
    if is_vision_pack(resolved):
        tokens_doc = load_vision_tokens(resolved)
        c = tokens_doc["tokens"]["colors"]
        typo = tokens_doc["tokens"]["typography"]
        text_primary = c["text"]["primary"]
        text_secondary = c["text"]["secondary"]
        brand_primary = c["brand"]["primary"]
        brand_accent = c["brand"]["accent"]
        primary_border = c["brand"]["primary_border"]
        font_family = typo["font_family"]
        grid_color = "rgba(148, 163, 184, 0.18)"
        zero_color = "rgba(148, 163, 184, 0.28)"
    else:
        from ui.theme.tokens import SHARED, get_theme

        theme = get_theme(resolved)
        colors = theme["colors"]
        text_primary = colors["text"]
        text_secondary = colors["text_muted"]
        brand_primary = colors["action"]
        brand_accent = colors["primary"]
        primary_border = colors["border"]
        font_family = SHARED["font_body"]
        grid_color = "rgba(148, 163, 184, 0.20)"
        zero_color = "rgba(148, 163, 184, 0.30)"

    return {
        "layout": {
            "paper_bgcolor": "rgba(0,0,0,0)",
            "plot_bgcolor": "rgba(0,0,0,0)",
            "font": {"family": font_family, "color": text_primary, "size": 12},
            "hoverlabel": {
                "bgcolor": "#FFFFFF",
                "bordercolor": primary_border,
                "font": {"family": font_family, "color": text_primary, "size": 12},
            },
        },
        "axis": {
            "automargin": True,
            "tickfont": {"color": text_secondary, "size": 12},
            "title_font": {"color": text_primary, "size": 13},
            "gridcolor": grid_color,
            "zerolinecolor": zero_color,
        },
        "bar_scale": [
            [0.0, "#93C5FD"],
            [0.5, brand_primary],
            [1.0, brand_accent],
        ],
        "rating_colors": {
            1: "#93C5FD",
            2: "#60A5FA",
            3: "#6366F1",
            4: "#4F46E5",
            5: "#3730A3",
        },
        "colorway": [brand_primary, brand_accent, "#60A5FA", "#818CF8", "#1D4ED8"],
        "text_primary": text_primary,
        "text_secondary": text_secondary,
        "brand_primary": brand_primary,
        "brand_accent": brand_accent,
    }


def get_active_vision_manifest(theme_name: str | None = None) -> dict[str, Any] | None:
    """Restituisce il manifest della visione attiva, o None se è un tema legacy non Vision Pack."""
    resolved = resolve_active_theme(theme_name)
    if not is_vision_pack(resolved):
        return None
    return load_vision_manifest(resolved)
