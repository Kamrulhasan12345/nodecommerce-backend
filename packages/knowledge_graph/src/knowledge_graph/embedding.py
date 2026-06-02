"""Embedding utilities."""

from collections.abc import Sequence

import numpy as np
import structlog
from sentence_transformers import SentenceTransformer

logger = structlog.get_logger(__name__)

_model: SentenceTransformer | None = None


def get_model() -> SentenceTransformer:
    global _model
    if _model is None:
        _model = SentenceTransformer("paraphrase-multilingual-MiniLM-L12-v2")
        logger.info("embedding_model.loaded", model="paraphrase-multilingual-MiniLM-L12-v2")
    return _model


def encode(text: str | Sequence[str]) -> np.ndarray:
    return get_model().encode(text, normalize_embeddings=True, show_progress_bar=False)


async def encode_node(node_name: str, node_type: str, district: str, upazila: str) -> list[float]:
    return encode(f"{node_name} {node_type} {district} {upazila}").tolist()


async def encode_product(name: str, category: str) -> list[float]:
    return encode(f"{name} {category}").tolist()
