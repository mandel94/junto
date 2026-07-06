"""
Batch embedding con sentence-transformers (intfloat/multilingual-e5-base).
Espone due funzioni pubbliche: embed_texts() e embed_single().
"""
import logging
import numpy as np
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

_model: SentenceTransformer | None = None


def _get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        logger.info("Loading embedding model: intfloat/multilingual-e5-base")
        _model = SentenceTransformer("intfloat/multilingual-e5-base")
        logger.debug("Embedding model loaded successfully")
    return _model


def embed_texts(texts: list[str]) -> np.ndarray:
    """Return L2-normalised embeddings (shape N×768) for a list of texts."""
    logger.debug("Computing embeddings for %d texts", len(texts))
    model = _get_model()
    embeddings = model.encode(texts, normalize_embeddings=True, show_progress_bar=False)
    logger.debug("Embeddings computed: shape=%s", embeddings.shape)
    return embeddings


def embed_single(text: str) -> np.ndarray:
    """Return L2-normalised embedding (shape 768,) for a single text."""
    logger.debug("Computing embedding for single text (%d chars)", len(text))
    return embed_texts([text])[0]
