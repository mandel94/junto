"""
Batch embedding con sentence-transformers (intfloat/multilingual-e5-base).
Espone due funzioni pubbliche: embed_texts() e embed_single().
"""
import numpy as np
from sentence_transformers import SentenceTransformer

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer("intfloat/multilingual-e5-base")
    return _model


def embed_texts(texts: list[str]) -> np.ndarray:
    """Return L2-normalised embeddings (shape N×768) for a list of texts."""
    model = _get_model()
    return model.encode(texts, normalize_embeddings=True, show_progress_bar=False)


def embed_single(text: str) -> np.ndarray:
    """Return L2-normalised embedding (shape 768,) for a single text."""
    return embed_texts([text])[0]
