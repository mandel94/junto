"""
Pulizia del testo degli annunci prima di mostrarlo.

Gli annunci arrivano dal web con formati diversi: entità HTML (&amp;), tag (<br>, <p>),
spazi non-breaking (U+00A0). Qui li normalizziamo in testo semplice. L'escape per
l'HTML di Streamlit si fa dopo, con html.escape, dove serve.
"""
import html
import re

_BR = re.compile(r"<\s*br\s*/?\s*>", re.IGNORECASE)
_TAG = re.compile(r"<[^>]+>")
_NBSP = re.compile(r"[  ]")
_SPACES = re.compile(r"[ \t]+")
_BLANK_LINES = re.compile(r"\n{3,}")

# Nomi del modello di ranking per l'interfaccia. "rocchio" e "lightgbm" sono i nomi tecnici.
_MODEL_LABELS = {"rocchio": "base", "lgbm": "avanzato", "lightgbm": "avanzato"}


def model_label(phase: str | None) -> str:
    """Nome leggibile del modello di ranking: 'base' (Rocchio) o 'avanzato' (LightGBM)."""
    return _MODEL_LABELS.get((phase or "").lower(), phase or "—")


def clean_text(value) -> str:
    """Testo semplice pronto per essere mostrato. Mai None."""
    if value is None:
        return ""
    s = str(value)
    s = _BR.sub("\n", s)          # <br> → a capo
    s = _TAG.sub("", s)           # tag HTML rimossi (prima di decodificare le entità)
    for _ in range(3):            # doppie codifiche (&amp;amp;) → testo reale
        decoded = html.unescape(s)
        if decoded == s:
            break
        s = decoded
    s = _NBSP.sub(" ", s)
    s = _SPACES.sub(" ", s)
    s = _BLANK_LINES.sub("\n\n", s)
    return s.strip()
