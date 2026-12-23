"""
Token del design system di Junto.

Tre livelli:
  1. primitivi  → la palette grezza (es. "lemon", "navy"), solo come riferimento
  2. semantici  → il ruolo di un colore (es. "primary", "text_muted"): i componenti
                  usano SOLO questi nomi, mai un colore esplicito
  3. componente/layout → raggi, spaziature, font, ombre

Ogni tema è una mappatura semantica diversa dello stesso sistema. Per aggiungere
un tema basta definire un nuovo dict in THEMES: nessun componente va modificato.

Regole di contrasto (WCAG 2.1): testo normale ≥ 4.5:1, testo grande ≥ 3:1.
Verificate in tests/test_theme.py.
"""

# ─── primitivi (riferimento, non usati direttamente dai componenti) ──────────
PRIMITIVES = {
    "lemon": "#FFD400",
    "lemon_cream": "#FFF8D6",
    "navy_900": "#0B1B3A",
    "navy_800": "#142B52",
    "navy_700": "#1E3A6E",
    "blue_600": "#1E4FD8",
    "blue_300": "#7FB2FF",
    "green_700": "#0A7A5A",
    "green_300": "#5FD4A8",
    "red_700": "#C22E3A",
    "red_300": "#FF8A95",
    "white": "#FFFFFF",
    "ice": "#F2F6FF",
    "slate_600": "#4A5878",
    "slate_300": "#A8B8D8",
}

# ─── layout / componente (uguali in tutti i temi) ────────────────────────────
SHARED = {
    "radius_sm": "10px",
    "radius_md": "16px",
    "radius_lg": "20px",
    "radius_pill": "999px",
    "space_1": "4px",
    "space_2": "8px",
    "space_3": "16px",
    "space_4": "24px",
    "space_5": "32px",
    "font_display": "'Space Grotesk', 'Inter', -apple-system, 'Segoe UI', sans-serif",
    "font_body": "'Inter', -apple-system, 'Segoe UI', Roboto, sans-serif",
    "font_mono": "'JetBrains Mono', 'SFMono-Regular', Consolas, monospace",
    "shadow_card": "0 1px 2px rgba(11, 27, 58, 0.06), 0 8px 24px rgba(11, 27, 58, 0.08)",
    "motion_fast": "150ms",
    "motion_base": "220ms",
}

# ─── temi: mappatura semantica ───────────────────────────────────────────────
# Chiavi semantiche obbligatorie: vedi REQUIRED_COLOR_KEYS.
THEMES = {
    # Tema chiaro di default: giallo limone dominante, blu come azione secondaria.
    "limonata": {
        "label": "Limonata",
        "base": "light",
        "colors": {
            "background": "#FFF8D6",     # pagina
            "surface": "#FFFFFF",        # card, pannelli
            "surface_muted": "#FFFBEA",  # fondo di aree secondarie
            "border": "#E8DDAE",
            "text": "#0B1B3A",
            "text_muted": "#4A5878",
            "primary": "#FFD400",        # riempimento dell'azione principale / match top
            "primary_text": "#0B1B3A",   # testo sopra il primario (mai giallo su bianco)
            "action": "#1E4FD8",         # link, azioni secondarie
            "action_text": "#FFFFFF",
            "action_soft": "#E6EDFF",    # fondo badge secondari
            "success": "#0A7A5A",
            "success_soft": "#DDF5EC",
            "destructive": "#C22E3A",
            "destructive_soft": "#FDE7E9",
            "focus": "#1E4FD8",
        },
    },
    # Tema Aurora Glass: Light Frosted Glassmorphism (Design Vision Pack v1.0.0).
    "aurora-glass": {
        "label": "Aurora Glass",
        "base": "light",
        "colors": {
            "background": "#F8FAFC",
            "surface": "#FFFFFF",
            "surface_muted": "#F5F7FB",
            "border": "#DBEAFE",
            "text": "#0F172A",
            "text_muted": "#64748B",
            "primary": "#2563EB",
            "primary_text": "#FFFFFF",
            "action": "#1D4ED8",
            "action_text": "#FFFFFF",
            "action_soft": "#EFF6FF",
            "success": "#15803D",
            "success_soft": "#F0FDF4",
            "destructive": "#B91C1C",
            "destructive_soft": "#FEE2E2",
            "focus": "#2563EB",
        },
    },
    # Tema Light Frosted Glass: superfici vetro chiaro su mesh pastello morbido.
    "frosted_glass": {
        "label": "Light Frosted Glass",
        "base": "light",
        "colors": {
            "background": "#F4F7FC",
            "surface": "#FFFFFF",
            "surface_muted": "#EDF2FA",
            "border": "#CBD5E1",
            "text": "#111827",
            "text_muted": "#374151",
            "primary": "#2563EB",
            "primary_text": "#FFFFFF",
            "action": "#1D4ED8",
            "action_text": "#FFFFFF",
            "action_soft": "#DBEAFE",
            "success": "#047857",
            "success_soft": "#D1FAE5",
            "destructive": "#B91C1C",
            "destructive_soft": "#FEE2E2",
            "focus": "#2563EB",
        },
    },
    # Tema scuro: navy profondo, giallo come accento, blu chiaro per le azioni.
    "te_freddo": {
        "label": "Tè freddo",
        "base": "dark",
        "colors": {
            "background": "#0B1B3A",
            "surface": "#142B52",
            "surface_muted": "#10233F",
            "border": "#2A4170",
            "text": "#F2F6FF",
            "text_muted": "#A8B8D8",
            "primary": "#FFD400",
            "primary_text": "#0B1B3A",
            "action": "#7FB2FF",
            "action_text": "#0B1B3A",
            "action_soft": "#1B3A6B",
            "success": "#5FD4A8",
            "success_soft": "#123D33",
            "destructive": "#FF8A95",
            "destructive_soft": "#4A1D26",
            "focus": "#FFD400",
        },
    },
}

DEFAULT_THEME = "limonata"

REQUIRED_COLOR_KEYS = {
    "background", "surface", "surface_muted", "border",
    "text", "text_muted",
    "primary", "primary_text",
    "action", "action_text", "action_soft",
    "success", "success_soft",
    "destructive", "destructive_soft",
    "focus",
}

# Coppie (testo, sfondo) che devono superare il contrasto minimo.
# (chiave testo, chiave sfondo, rapporto minimo)
TEXT_ON_BACKGROUND_PAIRS = [
    ("text", "background", 4.5),
    ("text", "surface", 4.5),
    ("text", "surface_muted", 4.5),
    ("text_muted", "background", 4.5),
    ("text_muted", "surface", 4.5),
    ("primary_text", "primary", 4.5),
    ("action_text", "action", 4.5),
    ("action", "surface", 4.5),
    ("action", "action_soft", 4.5),
    ("success", "surface", 4.5),
    ("success", "success_soft", 4.5),
    ("destructive", "surface", 4.5),
    ("destructive", "destructive_soft", 4.5),
    ("text", "action_soft", 4.5),
]


def get_theme(name: str | None) -> dict:
    """Restituisce il tema richiesto, o quello di default se il nome non esiste."""
    return THEMES.get(name or DEFAULT_THEME, THEMES[DEFAULT_THEME])
