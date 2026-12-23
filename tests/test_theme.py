"""Token del design system, Vision Packs (`ui/themes/`), contrasto WCAG e CSS generato."""
import re

import pytest

from ui.theme.contrast import contrast_ratio
from ui.theme.css import build_css
from ui.theme.loader import (
    compile_tokens_to_css_vars,
    get_plotly_theme,
    is_vision_pack,
    resolve_active_theme,
)
from ui.theme.tokens import (
    REQUIRED_COLOR_KEYS,
    TEXT_ON_BACKGROUND_PAIRS,
    THEMES,
    get_theme,
)
from ui.themes.registry import (
    get_vision_dir,
    list_visions,
    load_vision_manifest,
    load_vision_tokens,
    validate_vision,
)

HEX = re.compile(r"^#[0-9A-Fa-f]{6}$")


@pytest.mark.parametrize("name", sorted(THEMES))
def test_theme_defines_all_required_semantic_colors(name):
    colors = THEMES[name]["colors"]
    missing = REQUIRED_COLOR_KEYS - colors.keys()
    assert not missing, f"{name}: mancano {sorted(missing)}"


@pytest.mark.parametrize("name", sorted(THEMES))
def test_theme_colors_are_hex(name):
    for key, value in THEMES[name]["colors"].items():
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


@pytest.mark.parametrize("name", ["limonata", "aurora-glass", "legacy-v1"])
def test_component_rules_use_variables_not_hardcoded_colors(name):
    """Fuori da :root il CSS non deve contenere colori esadecimali: solo variabili."""
    css = build_css(name)
    outside_root = re.sub(r":root\s*\{.*?\}", "", css, flags=re.S)
    assert not re.search(r"#[0-9A-Fa-f]{3,6}\b", outside_root), (
        f"{name}: colore hardcoded fuori da :root"
    )


def test_unknown_theme_falls_back_to_default():
    assert get_theme("non-esiste") is THEMES["limonata"]
    assert get_theme(None) is THEMES["limonata"]


def test_vision_packs_registered_and_valid():
    visions = list_visions()
    assert "aurora-glass" in visions
    assert "legacy-v1" in visions
    for v in visions:
        assert is_vision_pack(v)
        assert validate_vision(v) == [], f"Errori validazione visione {v}"


def test_aurora_glass_manifest_and_references_exist():
    manifest = load_vision_manifest("aurora-glass")
    assert manifest["theme_name"] == "aurora-glass"
    assert manifest["version"] == "1.0.0"
    assert manifest["base_mode"] == "light"
    vdir = get_vision_dir("aurora-glass")
    refs = manifest.get("references") or []
    assert len(refs) == 4
    for rel in refs:
        assert (vdir / rel).is_file(), f"Mockup di riferimento mancante: {rel}"


def test_aurora_glass_tokens_compile_into_root_and_plotly():
    tokens_doc = load_vision_tokens("aurora-glass")
    vars_map = compile_tokens_to_css_vars(tokens_doc)
    assert vars_map["bg-base"] == "#F8FAFC"
    assert vars_map["glass-bg-default"] == "rgba(255, 255, 255, 0.68)"
    assert vars_map["glass-bg-strong"] == "rgba(255, 255, 255, 0.82)"
    assert vars_map["glass-blur-radius"] == "16px"
    assert vars_map["brand-primary"] == "#2563EB"
    assert vars_map["font-size-kpi"] == "32px"
    assert vars_map["radius-card"] == "16px"
    assert vars_map["progress-height-discrete"] == "7px"

    css = build_css("aurora-glass")
    assert "--glass-bg-default: rgba(255, 255, 255, 0.68);" in css
    assert "--progress-height-discrete: 7px;" in css
    assert ".junto-progress-segment" in css
    assert ".junto-kpi-value" in css

    pt = get_plotly_theme("aurora-glass")
    assert pt["layout"]["paper_bgcolor"] == "rgba(0,0,0,0)"
    assert pt["layout"]["plot_bgcolor"] == "rgba(0,0,0,0)"
    assert pt["brand_primary"] == "#2563EB"
    assert pt["brand_accent"] == "#4F46E5"
    assert pt["text_primary"] == "#0F172A"


def test_resolve_active_theme_respects_env_override(monkeypatch):
    monkeypatch.setenv("JUNTO_THEME", "legacy-v1")
    assert resolve_active_theme() == "legacy-v1"
    assert resolve_active_theme("aurora-glass") == "aurora-glass"
