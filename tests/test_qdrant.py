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
