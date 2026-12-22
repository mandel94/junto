"""Rilevamento centralizzato della Modalità Demo (`JUNTO_DEMO_MODE=1`)."""
from __future__ import annotations

import os


def is_demo_mode() -> bool:
    """Restituisce True quando la variabile d'ambiente `JUNTO_DEMO_MODE` vale `'1'`."""
    return os.getenv("JUNTO_DEMO_MODE", "0").strip() == "1"
