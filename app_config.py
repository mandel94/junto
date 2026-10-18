"""
Lettura di config/settings.yaml. Il file viene riletto a ogni chiamata
(così le modifiche hanno effetto senza riavviare l'app né il cron).
"""
from pathlib import Path

import yaml

_CFG_PATH = Path(__file__).parent / "config" / "settings.yaml"


def load_settings() -> dict:
    with open(_CFG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f) or {}
