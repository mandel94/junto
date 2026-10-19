"""Token del design system: completezza, contrasto WCAG e CSS generato."""
import re

import pytest

from ui.theme.contrast import contrast_ratio
from ui.theme.css import build_css
from ui.theme.tokens import (
    REQUIRED_COLOR_KEYS,
    TEXT_ON_BACKGROUND_PAIRS,
    THEMES,
    get_theme,
)

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


@pytest.mark.parametrize("name", sorted(THEMES))
def test_theme_defines_all_required_semantic_colors(name):
    colors = THEMES[name]["colors"]
    missing = REQUIRED_COLOR_KEYS - colors.keys()
    assert not missing, f"{name}: mancano {sorted(missing)}"


@pytest.mark.parametrize("name", sorted(THEMES))
def test_theme_colors_are_hex_except_highlight(name):
    for key, value in THEMES[name]["colors"].items():
        if key == "highlight":
            continue  # rgba con trasparenza, usato solo come sfondo
        assert HEX.match(value), f"{name}.{key} non è #RRGGBB: {value!r}"


@pytest.mark.parametrize("name", sorted(THEMES))
@pytest.mark.parametrize("fg_key, bg_key, minimum", TEXT_ON_BACKGROUND_PAIRS)
def test_text_meets_wcag_contrast(name, fg_key, bg_key, minimum):
    colors = THEMES[name]["colors"]
    ratio = contrast_ratio(colors[fg_key], colors[bg_key])
    assert ratio >= minimum, (
        f"{name}: {fg_key} su {bg_key} = {ratio:.2f}:1, serve almeno {minimum}:1"
    )


def test_primary_yellow_is_never_text_on_white():
    """Il giallo limone non deve mai essere usato come testo su bianco (contrasto troppo basso)."""
    colors = THEMES["limonata"]["colors"]
    assert contrast_ratio(colors["primary"], colors["surface"]) < 3.0


@pytest.mark.parametrize("name", sorted(THEMES))
def test_generated_css_defines_variables_for_every_token(name):
    css = build_css(name)
    for key in THEMES[name]["colors"]:
        assert f"--{key.replace('_', '-')}:" in css


def test_component_rules_use_variables_not_hardcoded_colors():
    """Fuori da :root il CSS non deve contenere colori esadecimali: solo variabili."""
    css = build_css("limonata")
    outside_root = re.sub(r":root\s*\{.*?\}", "", css, flags=re.S)
    assert not re.search(r"#[0-9A-Fa-f]{3,6}\b", outside_root), "colore hardcoded fuori da :root"


def test_unknown_theme_falls_back_to_default():
    assert get_theme("non-esiste") is THEMES["limonata"]
    assert get_theme(None) is THEMES["limonata"]
