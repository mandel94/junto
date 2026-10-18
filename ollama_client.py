"""
Client Ollama condiviso: legge host e timeout da config/settings.yaml.
Senza timeout una chiamata lenta o bloccata può tenere appesa la UI all'infinito.
"""
from pathlib import Path

import ollama
import yaml

_CFG_PATH = Path(__file__).parent / "config" / "settings.yaml"


def _ollama_cfg() -> dict:
    with open(_CFG_PATH, encoding="utf-8") as f:
        return yaml.safe_load(f).get("ollama", {})


def get_ollama_client() -> ollama.Client:
    cfg = _ollama_cfg()
    return ollama.Client(
        host=cfg.get("base_url", "http://localhost:11434"),
        timeout=float(cfg.get("timeout_seconds", 600)),
    )


def get_ollama_model() -> str:
    return _ollama_cfg().get("model", "qwen2.5")
