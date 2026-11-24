"""Search the books: embed the question, ask Qdrant, and say how each searched ranked each result.

The two searches (by meaning and by words) and their fusion are done by Qdrant in one query. To show
*why* a passage is in the results, the two searches are also asked on their own, for the same number of
candidates, and each result is given its place in each list.
"""

from collections.abc import Callable
from dataclasses import dataclass

from knowledge_assistant.index.qdrant import Hit, Qdrant


@dataclass(frozen=True)
class Result:
    hit: Hit
    dense_rank: int | None  # the place in the search by meaning, from 1; None if it is not among the candidates
    sparse_rank: int | None  # the place in the search by words


def _ranks(hits: list[Hit]) -> dict[str, int]:
    return {hit.id: place for place, hit in enumerate(hits, start=1)}


def search_books(
    qdrant: Qdrant,
    embed: Callable[[list[str]], list],
    question: str,
    *,
    mode: str,
    top: int,
    candidates: int,
    rrf_k: int,
) -> list[Result]:
    question = question.strip()
    if not question:
        raise ValueError("the question is empty")
    embedding = embed([question])[0]
    dense = [float(x) for x in embedding.dense]
    sparse = dict(embedding.sparse)

    if mode == "hybrid":
        hits = qdrant.search(dense, sparse, mode="hybrid", limit=top, candidates=candidates, rrf_k=rrf_k)
        by_meaning = _ranks(qdrant.search(dense, sparse, mode="dense", limit=candidates))
        by_words = _ranks(qdrant.search(dense, sparse, mode="sparse", limit=candidates))
        return [Result(hit, by_meaning.get(hit.id), by_words.get(hit.id)) for hit in hits]

    hits = qdrant.search(dense, sparse, mode=mode, limit=top)
    return [
        Result(hit, place if mode == "dense" else None, place if mode == "sparse" else None)
        for place, hit in enumerate(hits, start=1)
    ]
