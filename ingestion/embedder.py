"""
Batch embedding con sentence-transformers (intfloat/multilingual-e5-base).
Espone due funzioni pubbliche: embed_texts() e embed_single().
"""
import logging
import os

# Forza modalità offline prima dell'import per evitare richieste HTTP a Hugging Face
# quando il modello è già in cache locale.
os.environ.setdefault("HF_HUB_OFFLINE", "1")
os.environ.setdefault("TRANSFORMERS_OFFLINE", "1")

import numpy as np
from sentence_transformers import SentenceTransformer

logger = logging.getLogger(__name__)

_model: SentenceTransformer | None = None


MODEL_NAME = "intfloat/multilingual-e5-base"


def _get_model() -> SentenceTransformer:
    """
    Carica il modello una sola volta per processo. Prima prova la cache locale: senza
    rete il caricamento dura circa 5 s invece di 20-25 s, perché Hugging Face non viene
    interrogato a ogni avvio. Se la cache manca, ripiega sul download normale.
    """
    global _model
    if _model is None:
        logger.info("Loading embedding model: %s", MODEL_NAME)
        try:
            _model = SentenceTransformer(MODEL_NAME, local_files_only=True)
        except (OSError, ValueError):
            logger.info("Model not in local cache, downloading %s", MODEL_NAME)
            prev_hf = os.environ.pop("HF_HUB_OFFLINE", None)
            prev_tr = os.environ.pop("TRANSFORMERS_OFFLINE", None)
            try:
                _model = SentenceTransformer(MODEL_NAME)
            finally:
                if prev_hf is not None:
                    os.environ["HF_HUB_OFFLINE"] = prev_hf
                if prev_tr is not None:
                    os.environ["TRANSFORMERS_OFFLINE"] = prev_tr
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
