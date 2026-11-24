"""Turning text into vectors with bge-m3."""

from knowledge_assistant.embeddings.model import (
    Embedder,
    EmbedderMissing,
    Embedding,
    MemoryUse,
    resolve_device,
    sparse_from_weights,
)
from knowledge_assistant.embeddings.similarity import dense_similarity, lexical_score

__all__ = [
    "Embedder",
    "EmbedderMissing",
    "Embedding",
    "MemoryUse",
    "dense_similarity",
    "lexical_score",
    "resolve_device",
    "sparse_from_weights",
]
