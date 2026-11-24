from pathlib import Path

import numpy as np
import pytest

from builders import make_tokenizer
from knowledge_assistant.books import read_library
from knowledge_assistant.config import Settings
from knowledge_assistant.index.qdrant import Qdrant
from knowledge_assistant.index.sync import apply, make_plan, passage_id
from knowledge_assistant.passages import load_token_counter


class FakeEmbedder:
    """Stands in for bge-m3: a small vector for each text, and a record of what it was asked."""

    def __init__(self, fail_on_call: int | None = None) -> None:
        self.calls: list[list[str]] = []
        self.fail_on_call = fail_on_call

    def __call__(self, texts):
        self.calls.append(list(texts))
        if self.fail_on_call == len(self.calls):
            raise KeyboardInterrupt
        from types import SimpleNamespace

        return [SimpleNamespace(dense=np.full(4, 0.5, dtype=np.float32), sparse={1: 0.5}) for _ in texts]


@pytest.fixture
def setup(tmp_path, fake_qdrant):
    """A books folder, a fake Qdrant and the pieces `apply` needs."""
    root = tmp_path / "books"
    root.mkdir()
    server = fake_qdrant()
    settings = Settings(passages={"target_tokens": 20, "overlap_tokens": 5, "min_tokens": 5})
    counter = load_token_counter(make_tokenizer(tmp_path / "tokenizer.json"))

    class Setup:
        pass

    s = Setup()
    s.root, s.server, s.settings, s.counter = root, server, settings, counter
    s.qdrant = Qdrant(server.url, "books")
    s.embedder = FakeEmbedder()

    def write(name: str, text: str) -> None:
        (root / name).write_text(text)

    def run(embedder=None, group_size=64, **settings_changes):
        books = [item for item in read_library(root) if hasattr(item, "units")]
        used = settings if not settings_changes else Settings(**settings_changes)
        plan = make_plan(books, root, s.qdrant.state(), used)
        result = apply(plan, root, s.qdrant, embedder or s.embedder, counter, used, group_size=group_size)
        return plan, result

    s.write, s.run = write, run
    return s


def sentences(word: str, count: int = 12) -> str:
    return " ".join(f"Boil the {word} for a minute." for _ in range(count))


def test_every_passage_is_stored_with_its_vectors_and_what_a_citation_needs(setup):
    setup.write("water.txt", "Survival Notes\n\n" + sentences("water"))

    plan, result = setup.run()

    assert [item.status for item in plan.todo] == ["new"]
    points = list(setup.server.points().values())
    assert len(points) == result.passages > 1
    first = min(points, key=lambda p: p["payload"]["index"])
    assert first["payload"]["book"] == "water.txt"
    assert first["payload"]["title"] == "water"  # the file name: nothing else says better
    assert first["payload"]["total"] == len(points)
    assert "Boil the water" in first["payload"]["text"]
    assert first["vector"]["sparse"] == {"indices": [1], "values": [0.5]}


def test_the_texts_that_are_embedded_are_the_passages(setup):
    setup.write("water.txt", sentences("water"))

    setup.run()

    stored = {p["payload"]["text"] for p in setup.server.points().values()}
    embedded = {text for call in setup.embedder.calls for text in call}
    assert stored == embedded


def test_a_second_run_has_nothing_to_do_and_embeds_nothing(setup):
    setup.write("water.txt", sentences("water"))
    setup.write("fire.txt", sentences("fire"))
    setup.run()
    calls = len(setup.embedder.calls)
    stored = dict(setup.server.points())

    plan, result = setup.run()

    assert plan.todo == [] and plan.removed == [] and sorted(plan.unchanged) == ["fire.txt", "water.txt"]
    assert result.passages == 0
    assert len(setup.embedder.calls) == calls
    assert setup.server.points() == stored


def test_a_changed_file_is_replaced_and_the_old_passages_are_gone(setup):
    setup.write("water.txt", sentences("water", 12))
    setup.write("fire.txt", sentences("fire"))
    setup.run()
    setup.write("water.txt", sentences("river", 4))

    plan, _ = setup.run()

    assert [(item.name, item.status) for item in plan.todo] == [("water.txt", "changed")]
    texts = [p["payload"]["text"] for p in setup.server.points().values() if p["payload"]["book"] == "water.txt"]
    assert texts and all("river" in text and "water" not in text for text in texts)
    totals = {p["payload"]["total"] for p in setup.server.points().values() if p["payload"]["book"] == "water.txt"}
    assert totals == {len(texts)}  # the book got shorter: no stale passages are left


def test_a_new_file_is_added_without_touching_the_others(setup):
    setup.write("water.txt", sentences("water"))
    setup.run()
    calls = len(setup.embedder.calls)

    setup.write("fire.txt", sentences("fire"))
    plan, _ = setup.run()

    assert [(item.name, item.status) for item in plan.todo] == [("fire.txt", "new")]
    assert all("fire" in text for text in setup.embedder.calls[calls])
    assert {p["payload"]["book"] for p in setup.server.points().values()} == {"water.txt", "fire.txt"}


def test_a_deleted_file_disappears_from_the_index(setup):
    setup.write("water.txt", sentences("water"))
    setup.write("fire.txt", sentences("fire"))
    setup.run()
    (setup.root / "fire.txt").unlink()

    plan, result = setup.run()

    assert plan.removed == ["fire.txt"] and result.removed == ["fire.txt"]
    assert {p["payload"]["book"] for p in setup.server.points().values()} == {"water.txt"}


def test_a_new_title_re_indexes_that_book_only(setup):
    setup.write("water.txt", sentences("water"))
    setup.write("fire.txt", sentences("fire"))
    setup.run()

    books = [b for b in read_library(setup.root) if hasattr(b, "units")]
    from dataclasses import replace

    retitled = [replace(b, title="Water Handbook") if b.path.name == "water.txt" else b for b in books]
    plan = make_plan(retitled, setup.root, setup.qdrant.state(), setup.settings)

    assert [(item.name, item.status) for item in plan.todo] == [("water.txt", "changed")]
    apply(plan, setup.root, setup.qdrant, setup.embedder, setup.counter, setup.settings)
    titles = {p["payload"]["book"]: p["payload"]["title"] for p in setup.server.points().values()}
    assert titles == {"water.txt": "Water Handbook", "fire.txt": "fire"}


def test_another_passage_size_re_indexes_every_book(setup):
    setup.write("water.txt", sentences("water"))
    setup.run()

    plan, _ = setup.run(passages={"target_tokens": 30, "overlap_tokens": 5, "min_tokens": 5})

    assert [item.status for item in plan.todo] == ["changed"]


def test_another_embedding_model_re_indexes_every_book(setup):
    setup.write("water.txt", sentences("water"))
    setup.run()

    plan, _ = setup.run(
        passages={"target_tokens": 20, "overlap_tokens": 5, "min_tokens": 5}, models={"embedding": "other-model"}
    )

    assert [item.status for item in plan.todo] == ["changed"]


def test_a_run_that_is_stopped_halfway_leaves_the_index_usable_and_the_next_run_finishes(setup):
    setup.write("a_water.txt", sentences("water"))
    setup.write("b_fire.txt", sentences("fire", 40))
    setup.run()  # both books are indexed once
    setup.write("b_fire.txt", sentences("smoke", 40))

    with pytest.raises(KeyboardInterrupt):
        setup.run(embedder=FakeEmbedder(fail_on_call=2), group_size=3)  # the 2nd group of 3 passages never arrives

    mixed = [p["payload"]["text"] for p in setup.server.points().values() if p["payload"]["book"] == "b_fire.txt"]
    assert any("fire" in t for t in mixed) and any("smoke" in t for t in mixed)  # still searchable, a little old
    plan, _ = setup.run()
    assert [(item.name, item.status) for item in plan.todo] == [("b_fire.txt", "changed")]
    final = [p["payload"]["text"] for p in setup.server.points().values() if p["payload"]["book"] == "b_fire.txt"]
    assert final and all("smoke" in t for t in final)
    assert setup.run()[0].todo == []


def test_a_stopped_first_run_is_finished_by_the_next(setup):
    setup.write("water.txt", sentences("water", 40))

    with pytest.raises(KeyboardInterrupt):
        setup.run(embedder=FakeEmbedder(fail_on_call=2), group_size=3)

    assert 0 < len(setup.server.points())
    plan, _ = setup.run()
    assert [(item.name, item.status) for item in plan.todo] == [("water.txt", "changed")]
    assert setup.run()[0].todo == []


def test_passage_ids_do_not_change_between_runs():
    assert passage_id("sub/a.txt", 3) == passage_id("sub/a.txt", 3)
    assert passage_id("sub/a.txt", 3) != passage_id("sub/a.txt", 4)
    assert passage_id("sub/a.txt", 3) != passage_id("sub/b.txt", 3)


def test_progress_is_reported_for_each_book(setup):
    setup.write("water.txt", sentences("water"))
    setup.write("fire.txt", sentences("fire"))
    seen = []
    books = [b for b in read_library(setup.root) if hasattr(b, "units")]
    plan = make_plan(books, setup.root, {}, setup.settings)

    apply(
        plan, setup.root, setup.qdrant, setup.embedder, setup.counter, setup.settings,
        on_book=lambda number, total, item, passages, seconds: seen.append((number, total, item.name, passages)),
    )  # fmt: skip

    assert [(n, t, name) for n, t, name, _ in seen] == [(1, 2, "fire.txt"), (2, 2, "water.txt")]
    assert all(passages > 0 for *_, passages in seen)
