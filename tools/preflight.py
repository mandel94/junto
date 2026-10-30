"""
Controlli prima dell'avvio di Junto, richiamati da `make check`.
Esce con codice 1 al primo problema, con un messaggio che dice cosa fare.

Uso: python tools/preflight.py [porta]
"""
import json
import os
import socket
import sys
import urllib.error
import urllib.request
from pathlib import Path

import yaml
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

DEFAULT_OLLAMA_URL = "http://localhost:11434"
DEFAULT_PORT = 8520


def fail(msg: str) -> None:
    print(f"[ERRORE] {msg}")
    sys.exit(1)


def ok(msg: str) -> None:
    print(f"[ok] {msg}")


def check_python() -> None:
    version = sys.version.split()[0]
    if sys.version_info < (3, 11):
        fail(f"Python 3.11 o superiore richiesto, trovato {version}")
    ok(f"Python {version}")


def check_env_file() -> None:
    if not (ROOT / ".env").exists():
        fail("manca il file .env nella root del progetto (vedi README)")
    ok(".env presente")


def check_port(port: int) -> None:
    with socket.socket() as sock:
        if sock.connect_ex(("127.0.0.1", port)) == 0:
            fail(f"la porta {port} è già occupata: l'app è già in esecuzione?")
    ok(f"porta {port} libera")


def check_ollama() -> None:
    settings = yaml.safe_load((ROOT / "config" / "settings.yaml").read_text(encoding="utf-8"))
    model = settings["ollama"]["model"]
    base = os.environ.get("OLLAMA_BASE_URL", DEFAULT_OLLAMA_URL).rstrip("/")
    try:
        with urllib.request.urlopen(f"{base}/api/tags", timeout=5) as resp:
            installed = [m["name"] for m in json.loads(resp.read().decode("utf-8"))["models"]]
    except (OSError, ValueError, KeyError):
        fail(f"Ollama non risponde su {base}: avvia Ollama e riprova")
    if not any(name == model or name.startswith(f"{model}:") for name in installed):
        fail(f"modello '{model}' non presente in Ollama: esegui `ollama pull {model}`")
    ok(f"Ollama attivo, modello '{model}' disponibile")


def check_db() -> None:
    from db.connection import get_connection

    try:
        conn = get_connection()
    except Exception as exc:  # noqa: BLE001 - qualunque errore di connessione va mostrato
        fail(f"PostgreSQL non raggiungibile: {exc}")
    conn.close()
    ok("PostgreSQL raggiungibile")


def main() -> None:
    port = int(sys.argv[1]) if len(sys.argv) > 1 else DEFAULT_PORT
    check_python()
    check_env_file()
    load_dotenv(ROOT / ".env")
    check_port(port)
    check_ollama()
    check_db()
    print("Tutto pronto.")


if __name__ == "__main__":
    main()
