"""
Client del worker LightGBM (ranking/lgbm_worker.py): addestra e predice in un processo figlio.

Questo modulo NON importa lightgbm: così il processo genitore (Streamlit, cron, test)
non carica mai la libreria nativa, e l'ordine degli import non può farla crashare.
"""
import pickle
import subprocess
import sys
import tempfile
from pathlib import Path

import numpy as np

_WORKER = Path(__file__).with_name("lgbm_worker.py")
_ROOT = Path(__file__).resolve().parents[1]
TIMEOUT_S = 600


class WorkerError(RuntimeError):
    """Il worker LightGBM è terminato con errore (anche per crash nativo)."""


def _run(mode: str, request: dict) -> dict:
    with tempfile.TemporaryDirectory() as tmp:
        in_path = Path(tmp) / "request.pkl"
        out_path = Path(tmp) / "result.pkl"
        in_path.write_bytes(pickle.dumps(request))
        proc = subprocess.run(
            [sys.executable, str(_WORKER), mode, str(in_path), str(out_path)],
            capture_output=True, cwd=_ROOT, timeout=TIMEOUT_S,
        )
        if proc.returncode != 0 or not out_path.exists():
            stderr = proc.stderr.decode(errors="replace")[-2000:]
            raise WorkerError(f"Worker LightGBM ({mode}) terminato con codice {proc.returncode}: {stderr}")
        return pickle.loads(out_path.read_bytes())


def train(X_train, y_train, X_val, params: dict) -> tuple[bytes, np.ndarray]:
    """Addestra un LGBMRegressor. Restituisce (modello serializzato, predizioni sul validation)."""
    result = _run("train", {
        "params": params,
        "X_train": np.asarray(X_train, dtype=float),
        "y_train": np.asarray(y_train, dtype=float),
        "X_val": np.asarray(X_val, dtype=float),
    })
    return result["blob"], result["preds_val"]


def predict(blob: bytes, X) -> np.ndarray:
    """Predizioni del modello serializzato da train()."""
    # psycopg restituisce i BYTEA come memoryview, che pickle non sa serializzare
    return _run("predict", {"blob": bytes(blob), "X": np.asarray(X, dtype=float)})["preds"]
