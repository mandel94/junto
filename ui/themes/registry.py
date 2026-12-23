"""
Registry dei Design Vision Pack in `ui/themes/`.

Ogni visione vive in una cartella autonoma (`ui/themes/<visione>/`) con:
  - manifest.json  (metadati e palette base Streamlit)
  - tokens.json    (contratto simbolico unico)
  - overrides.css  (regole stilistiche basate solo su variabili CSS)
  - references/    (opzionale: mockup di riferimento ufficiali)
"""
from __future__ import annotations

import json
from pathlib import Path
from typing import Any

THEMES_ROOT = Path(__file__).resolve().parent

REQUIRED_FILES = ("manifest.json", "tokens.json", "overrides.css")
REQUIRED_TOKEN_SECTIONS = ("colors", "typography", "geometry", "shadows", "motion")


def list_visions() -> list[str]:
    """Restituisce in ordine alfabetico i nomi delle visioni valide presenti in ui/themes/."""
    visions: list[str] = []
    if not THEMES_ROOT.exists():
        return visions
    for entry in sorted(THEMES_ROOT.iterdir()):
        if not entry.is_dir() or entry.name.startswith((".", "_")):
            continue
        if all((entry / fname).is_file() for fname in REQUIRED_FILES):
            visions.append(entry.name)
    return visions


def get_vision_dir(name: str) -> Path:
    """Restituisce il percorso della cartella di una visione, sollevando KeyError se assente."""
    vision_dir = THEMES_ROOT / name
    if not vision_dir.is_dir() or not all((vision_dir / f).is_file() for f in REQUIRED_FILES):
        available = ", ".join(list_visions()) or "nessuna"
        raise KeyError(f"Visione '{name}' non trovata in {THEMES_ROOT} (disponibili: {available})")
    return vision_dir


def load_vision_manifest(name: str) -> dict[str, Any]:
    """Carica manifest.json della visione richiesta."""
    path = get_vision_dir(name) / "manifest.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_vision_tokens(name: str) -> dict[str, Any]:
    """Carica tokens.json della visione richiesta."""
    path = get_vision_dir(name) / "tokens.json"
    return json.loads(path.read_text(encoding="utf-8"))


def load_vision_overrides_css(name: str) -> str:
    """Carica overrides.css della visione richiesta."""
    path = get_vision_dir(name) / "overrides.css"
    return path.read_text(encoding="utf-8")


def validate_vision(name: str) -> list[str]:
    """Valida la struttura minima di un Vision Pack; restituisce la lista di errori (vuota se ok)."""
    errors: list[str] = []
    try:
        vision_dir = get_vision_dir(name)
    except KeyError as exc:
        return [str(exc)]

    try:
        manifest = json.loads((vision_dir / "manifest.json").read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return [f"manifest.json non valido: {exc}"]

    for field in ("theme_name", "label", "version", "base_mode"):
        if not manifest.get(field):
            errors.append(f"manifest.json: campo obbligatorio mancante '{field}'")
    if manifest.get("theme_name") != name:
        errors.append(
            f"manifest.json: theme_name='{manifest.get('theme_name')}' diverso dalla cartella '{name}'"
        )

    try:
        tokens_doc = json.loads((vision_dir / "tokens.json").read_text(encoding="utf-8"))
    except Exception as exc:  # noqa: BLE001
        return errors + [f"tokens.json non valido: {exc}"]

    if tokens_doc.get("theme_name") != name:
        errors.append(
            f"tokens.json: theme_name='{tokens_doc.get('theme_name')}' diverso dalla cartella '{name}'"
        )
    tokens = tokens_doc.get("tokens")
    if not isinstance(tokens, dict):
        errors.append("tokens.json: sezione 'tokens' mancante o non valida")
    else:
        for sec in REQUIRED_TOKEN_SECTIONS:
            if sec not in tokens or not isinstance(tokens[sec], dict):
                errors.append(f"tokens.json: sezione 'tokens.{sec}' mancante")

    css = (vision_dir / "overrides.css").read_text(encoding="utf-8").strip()
    if not css:
        errors.append("overrides.css vuoto")

    return errors
