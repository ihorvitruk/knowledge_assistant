import threading
import time

import pytest

from knowledge_assistant.index.qdrant import Hit, QdrantError
from knowledge_assistant.search import Result
from knowledge_assistant.search.combined import SearchFailed, search_all
from knowledge_assistant.wiki.articles import WikiPassage
from knowledge_assistant.wiki.kiwix import KiwixError
from knowledge_assistant.wiki.search import WikiResult, WikiSearch

QUESTION = "how do I make river water safe to drink"


def book(number: int, text: str, *, name: str = "survival.pdf", index: int | None = None) -> Result:
    payload = {
        "book": name, "index": number if index is None else index, "title": "Survival", "author": "A. Writer",
        "kind": "page", "location": str(number), "text": text, "tokens": 10,
    }  # fmt: skip
    return Result(Hit(f"{name}-{number}", 0.03, payload), dense_rank=number, sparse_rank=None)


def wiki(index: int, text: str, *, title: str = "Water", zim: str = "Wikipedia") -> WikiResult:
    passage = WikiPassage(zim, title, "Safety", text, 10, f"http://kiwix/content/{zim}/{title}", index)
    return WikiResult(passage, 0.6)


def scorer(table: dict[str, float], calls: list | None = None):
    """A reranker that scores a passage by the first word of the table that its text contains."""

    def score(question: str, texts: list[str]) -> list[float]:
        if calls is not None:
            calls.append((question, list(texts)))
        return [next((v for k, v in table.items() if k in text), 0.0) for text in texts]

    return score


def run(books=(), wikis=(), table=None, *, top=8, calls=None, **changes):
    arguments = {
        "find_books": lambda: list(books),
        "find_keywords": lambda: ("river water boil", "made by the model"),
        "find_wiki": lambda keywords: WikiSearch(results=list(wikis), zims_searched=2, articles=3, passages=len(wikis)),
        "rerank": scorer(table or {}, calls),
    }
    arguments.update(changes)
    return search_all(QUESTION, top=top, **arguments)


def test_books_and_wikipedia_are_ranked_in_one_list_by_the_reranker_score():
    found = run(
        books=[book(1, "alpha book text"), book(2, "beta book text")],
        wikis=[wiki(0, "gamma wiki text"), wiki(1, "delta wiki text")],
        table={"alpha": 0.2, "beta": 0.9, "gamma": 0.7, "delta": 0.1},
    )

    assert [(r.candidate.source, round(r.score, 1)) for r in found.results] == [
        ("books", 0.9), ("wiki", 0.7), ("books", 0.2), ("wiki", 0.1),
    ]  # fmt: skip


def test_only_the_top_passages_are_returned():
    found = run(
        books=[book(n, f"book{n} text") for n in range(1, 7)],
        wikis=[wiki(n, f"wiki{n} text", title=f"T{n}") for n in range(1, 7)],
        table={f"book{n}": 0.1 * n for n in range(1, 7)},
        top=4,
    )

    assert len(found.results) == 4
    assert [r.score for r in found.results] == sorted((r.score for r in found.results), reverse=True)


def test_every_candidate_goes_to_the_reranker_in_one_call_with_the_question():
    calls: list = []

    run(books=[book(1, "alpha")], wikis=[wiki(0, "beta")], calls=calls)

    assert len(calls) == 1
    question, texts = calls[0]
    assert question == QUESTION and sorted(texts) == ["alpha", "beta"]


def test_the_counts_of_the_candidates_are_reported():
    found = run(books=[book(1, "a1"), book(2, "a2")], wikis=[wiki(0, "b1")])

    assert (found.books_candidates, found.wiki_candidates) == (2, 1)
    assert found.keywords == "river water boil" and found.keywords_note == "made by the model"


def test_the_same_text_from_a_book_and_from_wikipedia_is_reranked_once():
    calls: list = []

    found = run(
        books=[book(1, "Boil the water for one minute.")],
        wikis=[wiki(0, "boil the water for one minute")],
        table={"oil": 0.8}, calls=calls,
    )  # fmt: skip

    assert len(calls[0][1]) == 1 and len(found.results) == 1
    assert found.duplicates == 1


def test_a_passage_that_repeats_the_end_of_a_better_one_is_dropped():
    first = "Sentence one is long enough to be a good test. Sentence two is the end of the first passage here and now."
    second = "Sentence two is the end of the first passage here and now. Sentence three is new text and nothing else."
    found = run(
        books=[book(1, first, index=4), book(2, second, index=5), book(3, "Something else entirely.", index=9)],
        table={"Sentence one": 0.9, "Sentence three": 0.8, "Something": 0.1},
    )

    texts = [r.candidate.text for r in found.results]
    assert texts == [first, "Something else entirely."]
    assert found.overlaps == 1


def test_the_dropped_overlap_gives_its_place_to_the_next_candidate():
    first = "Sentence one is long enough to be a good test. Sentence two is the end of the first passage here and now."
    second = "Sentence two is the end of the first passage here and now. Sentence three is new text and nothing else."
    found = run(
        books=[book(1, first), book(2, second), book(3, "Other text.")],
        table={"Sentence one": 0.9, "Sentence three": 0.8, "Other": 0.5},
        top=2,
    )

    assert [r.candidate.text for r in found.results] == [first, "Other text."]


def test_passages_of_different_documents_are_never_overlaps():
    shared = "Sentence two is the end of the first passage here and now."
    found = run(
        books=[book(1, f"Start. {shared}", name="a.pdf"), book(1, f"{shared} End.", name="b.pdf")],
        table={"Start": 0.9, "End": 0.8},
    )

    assert len(found.results) == 2 and found.overlaps == 0


def test_without_wikipedia_the_books_still_answer_and_the_result_says_why():
    def down(keywords):
        raise KiwixError("no answer from kiwix-serve")

    found = run(books=[book(1, "alpha")], find_wiki=down)

    assert [r.candidate.source for r in found.results] == ["books"]
    assert found.wiki is None
    assert any("Wikipedia" in note and "no answer from kiwix-serve" in note for note in found.notes)


def test_wikipedia_with_no_article_found_says_so_and_the_books_still_answer():
    found = run(books=[book(1, "alpha")], wikis=[])

    assert len(found.results) == 1
    assert any("Wikipedia" in note and "nothing" in note for note in found.notes)


def test_without_the_books_index_wikipedia_still_answers_and_the_result_says_why():
    def down():
        raise QdrantError("no answer from Qdrant")

    found = run(wikis=[wiki(0, "gamma")], find_books=down)

    assert [r.candidate.source for r in found.results] == ["wiki"]
    assert any("books" in note and "no answer from Qdrant" in note for note in found.notes)


def test_when_neither_source_can_be_searched_it_is_an_error_that_names_both():
    def no_qdrant():
        raise QdrantError("no answer from Qdrant")

    def no_kiwix(keywords):
        raise KiwixError("no answer from kiwix-serve")

    with pytest.raises(SearchFailed) as error:
        run(find_books=no_qdrant, find_wiki=no_kiwix)

    assert "Qdrant" in str(error.value) and "kiwix-serve" in str(error.value)


def test_no_candidates_at_all_is_not_an_error_and_the_reranker_is_not_run():
    calls: list = []

    found = run(calls=calls)

    assert found.results == [] and calls == []


def test_an_empty_question_is_refused():
    with pytest.raises(ValueError):
        search_all("  ", top=8, find_books=list, find_keywords=lambda: ("", ""), find_wiki=None, rerank=None)


def test_the_keywords_are_made_while_the_books_are_searched():
    started = threading.Event()

    def keywords():
        started.set()
        time.sleep(0.2)
        return "river water", "made by the model"

    def books():
        # the keywords thread has started before the books search ends, and is still busy
        assert started.wait(1)
        return [book(1, "alpha")]

    begun = time.perf_counter()
    found = run(find_keywords=keywords, find_books=books)

    assert found.keywords == "river water"
    assert time.perf_counter() - begun < 1.0


def test_the_seconds_of_each_stage_are_reported():
    found = run(books=[book(1, "alpha")], wikis=[wiki(0, "beta")])

    assert set(found.seconds) == {"keywords", "books", "wiki", "rerank", "total"}
    assert all(value >= 0 for value in found.seconds.values())
