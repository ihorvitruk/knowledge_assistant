import pytest

from knowledge_assistant.index.qdrant import Point, Qdrant, QdrantError


def point(number: int, book: str = "a.txt", **payload) -> Point:
    return Point(
        id=f"00000000-0000-0000-0000-{number:012d}",
        dense=[0.5, 0.5, 0.5, 0.5],
        sparse={7: 0.25, 3: 1.5},
        payload={"book": book, "key": "k1", "total": 2, **payload},
    )


def test_a_missing_collection_is_created_with_both_vectors_and_the_payload_indexes(fake_qdrant):
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books")

    qdrant.ensure_collection(4)

    config = server.collections["books"]["config"]
    assert config["vectors"] == {"dense": {"size": 4, "distance": "Cosine"}}
    assert "sparse" in config["sparse_vectors"]
    indexed = [body["field_name"] for method, path, body in server.requests if path.endswith("/index")]
    assert sorted(indexed) == ["book", "key"]


def test_an_existing_collection_is_left_alone(fake_qdrant):
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books")
    qdrant.ensure_collection(4)
    before = len(server.requests)

    qdrant.ensure_collection(4)

    assert [method for method, _, _ in server.requests[before:]] == ["GET"]


def test_a_collection_made_for_another_vector_size_is_refused_with_the_way_out(fake_qdrant):
    server = fake_qdrant()
    Qdrant(server.url, "books").ensure_collection(4)

    with pytest.raises(QdrantError, match=r"4.*1024|1024.*4") as error:
        Qdrant(server.url, "books").ensure_collection(1024)

    assert "re-index" in str(error.value).lower() or "delete" in str(error.value).lower()


def test_upsert_sends_the_meaning_vector_and_the_word_weights(fake_qdrant):
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books")
    qdrant.ensure_collection(4)

    qdrant.upsert([point(1, text="Boil the water.")])

    stored = server.points()["00000000-0000-0000-0000-000000000001"]
    assert stored["vector"]["dense"] == [0.5, 0.5, 0.5, 0.5]
    assert stored["vector"]["sparse"] == {"indices": [3, 7], "values": [1.5, 0.25]}
    assert stored["payload"]["text"] == "Boil the water."


def test_delete_removes_only_the_points_that_match_the_filter(fake_qdrant):
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books")
    qdrant.ensure_collection(4)
    qdrant.upsert([point(1, "a.txt"), point(2, "b.txt")])

    qdrant.delete_book("a.txt")

    assert list(server.points()) == ["00000000-0000-0000-0000-000000000002"]


def test_delete_book_except_keeps_the_points_of_the_given_key(fake_qdrant):
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books")
    qdrant.ensure_collection(4)
    old, new = point(1), point(2)
    old.payload["key"] = "old"
    new.payload["key"] = "new"
    qdrant.upsert([old, new, point(3, "b.txt")])

    qdrant.delete_book("a.txt", except_key="new")

    assert sorted(p["payload"]["book"] + ":" + p["payload"]["key"] for p in server.points().values()) == [
        "a.txt:new",
        "b.txt:k1",
    ]


def test_state_counts_the_points_of_each_book_by_key_across_pages(fake_qdrant):
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books", page_size=2)
    qdrant.ensure_collection(4)
    qdrant.upsert([point(number, "a.txt") for number in range(1, 4)] + [point(4, "b.txt")])

    state = qdrant.state()

    assert state == {"a.txt": {"k1": (3, 2)}, "b.txt": {"k1": (1, 2)}}


def test_state_of_a_collection_that_does_not_exist_is_empty(fake_qdrant):
    server = fake_qdrant()

    assert Qdrant(server.url, "books").state() == {}


def test_count_says_how_many_points_there_are(fake_qdrant):
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books")
    qdrant.ensure_collection(4)
    qdrant.upsert([point(1), point(2)])

    assert qdrant.count() == 2


def test_qdrant_that_is_down_is_named_with_its_address(free_port):
    qdrant = Qdrant(f"http://127.0.0.1:{free_port}", "books")

    with pytest.raises(QdrantError, match=str(free_port)) as error:
        qdrant.state()

    assert "docker compose up -d" in str(error.value)


def test_an_error_from_qdrant_is_passed_on_in_its_own_words(fake_qdrant):
    server = fake_qdrant()
    server.broken = "Service internal error: disk full"

    with pytest.raises(QdrantError, match="disk full"):
        Qdrant(server.url, "books").ensure_collection(4)


# --- search ----------------------------------------------------------------------------------


def stored(number: int, dense: list[float], sparse: dict[int, float], **payload) -> Point:
    return Point(
        id=f"00000000-0000-0000-0000-{number:012d}",
        dense=dense,
        sparse=sparse,
        payload={"book": "a.txt", "key": "k1", "total": 3, "text": f"passage {number}", **payload},
    )


def search_index(fake_qdrant) -> Qdrant:
    """Three passages: 1 is near the question by meaning, 2 shares its words, 3 is near in both ways a little."""
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books")
    qdrant.ensure_collection(2)
    qdrant.upsert(
        [
            stored(1, [1.0, 0.0], {10: 0.1}),
            stored(2, [0.0, 1.0], {10: 0.9, 11: 0.5}),
            stored(3, [0.6, 0.8], {11: 0.2}),
        ]
    )
    return qdrant


def numbers(hits) -> list[str]:
    return [hit.payload["text"] for hit in hits]


def test_a_dense_search_ranks_by_meaning(fake_qdrant):
    qdrant = search_index(fake_qdrant)

    hits = qdrant.search([1.0, 0.0], {10: 1.0}, mode="dense", limit=3)

    assert numbers(hits) == ["passage 1", "passage 3"]  # passage 2 points away from the question: no hit
    assert hits[0].score > hits[1].score


def test_a_sparse_search_ranks_by_shared_words(fake_qdrant):
    qdrant = search_index(fake_qdrant)

    hits = qdrant.search([1.0, 0.0], {10: 1.0}, mode="sparse", limit=3)

    assert numbers(hits) == ["passage 2", "passage 1"]


def test_a_hybrid_search_fuses_the_two_lists_by_rank(fake_qdrant):
    qdrant = search_index(fake_qdrant)

    hits = qdrant.search([1.0, 0.0], {10: 1.0}, mode="hybrid", limit=3, rrf_k=60)

    # dense list: 1, 3; sparse list: 2, 1. Passage 1 is in both lists (ranks 1 and 2), so it comes first.
    assert numbers(hits) == ["passage 1", "passage 2", "passage 3"]
    assert hits[0].score == pytest.approx(1 / 60 + 1 / 61)  # Qdrant counts the ranks from 0
    assert hits[1].score == pytest.approx(1 / 60)  # passage 2: first in the sparse list only
    assert hits[2].score == pytest.approx(1 / 61)  # passage 3: second in the dense list only


def test_the_request_of_a_hybrid_search_has_two_prefetches_and_the_rank_fusion(fake_qdrant):
    server = fake_qdrant()
    qdrant = Qdrant(server.url, "books")
    qdrant.ensure_collection(2)

    qdrant.search([1.0, 0.0], {10: 1.0}, mode="hybrid", limit=5, candidates=30, rrf_k=60)

    method, path, body = server.requests[-1]
    assert path == "/collections/books/points/query"
    assert [(p["using"], p["limit"]) for p in body["prefetch"]] == [("dense", 30), ("sparse", 30)]
    assert body["prefetch"][1]["query"] == {"indices": [10], "values": [1.0]}
    assert body["query"] == {"rrf": {"k": 60}} and body["limit"] == 5


def test_a_hit_carries_the_fields_a_citation_needs_and_not_the_vectors(fake_qdrant):
    qdrant = search_index(fake_qdrant)

    hit = qdrant.search([1.0, 0.0], {10: 1.0}, mode="dense", limit=1)[0]

    assert hit.payload["text"] == "passage 1" and hit.payload["book"] == "a.txt"
    assert "vector" not in hit.payload


def test_searching_a_collection_that_does_not_exist_says_to_index_first(fake_qdrant):
    server = fake_qdrant()

    with pytest.raises(QdrantError, match="knowledge_assistant index"):
        Qdrant(server.url, "books").search([1.0, 0.0], {10: 1.0}, mode="dense", limit=3)


def test_a_search_mode_that_does_not_exist_is_refused(fake_qdrant):
    qdrant = search_index(fake_qdrant)

    with pytest.raises(ValueError, match="mode"):
        qdrant.search([1.0, 0.0], {10: 1.0}, mode="fuzzy", limit=3)
