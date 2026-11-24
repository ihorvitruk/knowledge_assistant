"""How alike two embeddings are."""

import numpy as np


def dense_similarity(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity. The dense vectors have length 1, so it is just the dot product:
    1 for the same direction, 0 for unrelated, and below 0 for opposite."""
    return float(np.dot(a, b))


def lexical_score(query: dict[int, float], passage: dict[int, float]) -> float:
    """Exact-word matching: the sum, over the words that both texts contain, of the
    product of their weights. Words in only one of the texts count for nothing."""
    return sum(weight * passage[token] for token, weight in query.items() if token in passage)
