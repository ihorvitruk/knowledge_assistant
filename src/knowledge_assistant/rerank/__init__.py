"""The reranker: reads a question and a passage together and says how well the passage answers it (ADR 0005)."""

from knowledge_assistant.rerank.model import Reranker, RerankerMissing

__all__ = ["Reranker", "RerankerMissing"]
