from types import SimpleNamespace

import numpy as np
import pytest

from knowledge_assistant.index.qdrant import Point, Qdrant
from knowledge_assistant.search import search_books


def make_embed(dense, sparse):
    asked: list[list[str]] = []

    def embed(texts):
        asked.append(list(texts))
        return [SimpleNamespace(dense=np.array(dense, dtype=np.float32), sparse=sparse) for _ in texts]

    embed.asked = asked
    return embed


@pytest.fixture
def qdrant(fake_qdrant):
    server = fake_qdrant()
    client = Qdrant(server.url, "books")
    client.ensure_collection(2)

    def point(number, dense, sparse):
        return Point(
            f"00000000-0000-0000-0000-{number:012d}",
            dense,
            sparse,
            {"book": "a.txt", "key": "k", "total": 3, "title": "A Book", "author": None, "kind": "page",
             "location": str(number), "text": f"passage {number}", "index": number},
        )  # fmt: skip

    client.upsert(
        [point(1, [1.0, 0.0], {10: 0.1}), point(2, [0.0, 1.0], {10: 0.9, 11: 0.5}), point(3, [0.6, 0.8], {11: 0.2})]
    )
    return client


def test_a_hybrid_result_says_where_each_search_ranked_it(qdrant):
    embed = make_embed([1.0, 0.0], {10: 1.0})

    results = search_books(qdrant, embed, "the question", mode="hybrid", top=3, candidates=30, rrf_k=60)

    ranks = [(r.hit.payload["text"], r.dense_rank, r.sparse_rank) for r in results]
    assert ranks == [("passage 1", 1, 2), ("passage 2", None, 1), ("passage 3", 2, None)]


def test_a_dense_search_has_only_the_meaning_rank(qdrant):
    results = search_books(qdrant, make_embed([1.0, 0.0], {10: 1.0}), "q", mode="dense", top=3, candidates=30, rrf_k=60)

    assert [(r.hit.payload["text"], r.dense_rank, r.sparse_rank) for r in results] == [
        ("passage 1", 1, None),
        ("passage 3", 2, None),
    ]


def test_a_sparse_search_has_only_the_word_rank(qdrant):
    results = search_books(qdrant, make_embed([1.0, 0.0], {10: 1.0}), "q", mode="sparse", top=3, candidates=30, rrf_k=60)

    assert [(r.hit.payload["text"], r.dense_rank, r.sparse_rank) for r in results] == [
        ("passage 2", None, 1),
        ("passage 1", None, 2),
    ]


def test_only_the_top_results_are_returned(qdrant):
    results = search_books(qdrant, make_embed([1.0, 0.0], {10: 1.0}), "q", mode="hybrid", top=2, candidates=30, rrf_k=60)

    assert [r.hit.payload["text"] for r in results] == ["passage 1", "passage 2"]


def test_the_question_is_embedded_once_as_it_was_asked(qdrant):
    embed = make_embed([1.0, 0.0], {10: 1.0})

    search_books(qdrant, embed, "  How do I boil water?  ", mode="hybrid", top=3, candidates=30, rrf_k=60)

    assert embed.asked == [["How do I boil water?"]]


def test_an_empty_question_is_refused(qdrant):
    with pytest.raises(ValueError, match="question"):
        search_books(qdrant, make_embed([1.0, 0.0], {10: 1.0}), "   ", mode="hybrid", top=3, candidates=30, rrf_k=60)
