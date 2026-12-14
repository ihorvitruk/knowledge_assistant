from knowledge_assistant.evals.questions import Question, SourceRef
from knowledge_assistant.evals.searchscore import Place, place_from_book, place_from_wiki_url, score_search


def question(sources, key_facts=("a", "b", "c"), type="both_sources"):
    return Question(
        id="q1", question="?", language="en", type=type, key_facts=tuple(key_facts), sources=tuple(sources)
    )


BOOK = SourceRef(kind="book", book="astro.pdf", pages=(421, 423), facts=(1, 2))
ARTICLE = SourceRef(kind="article", zim="wikipedia_en_all_nopic_2026-06", path="Clyde_Tombaugh", facts=(3,))


def test_a_book_page_range_that_overlaps_the_pages_matches():
    assert place_from_book("astro.pdf", "6-7") == Place("book", book="astro.pdf", first_page=6, last_page=7)
    assert place_from_book("astro.pdf", "422").matches(BOOK)
    assert place_from_book("astro.pdf", "423-424").matches(BOOK)
    assert place_from_book("astro.pdf", "419-421").matches(BOOK)
    assert not place_from_book("astro.pdf", "424-425").matches(BOOK)
    assert not place_from_book("other.pdf", "422").matches(BOOK)


def test_a_passage_without_a_page_never_matches_a_book_source():
    assert not place_from_book("astro.pdf", "Chapter 3").matches(BOOK)


def test_a_wikipedia_link_gives_the_zim_and_the_path():
    place = place_from_wiki_url(
        "http://localhost:8080/content/wikipedia_en_all_nopic_2026-06/Clyde_Tombaugh#History"
    )
    assert place == Place("article", zim="wikipedia_en_all_nopic_2026-06", path="Clyde_Tombaugh")
    assert place.matches(ARTICLE)


def test_a_percent_encoded_path_is_decoded():
    place = place_from_wiki_url("http://k/content/zim/Marie_Sk%C5%82odowska-Curie")
    assert place.path == "Marie_Skłodowska-Curie"


def test_ranks_metrics_and_fact_coverage():
    places = [
        place_from_wiki_url("http://k/content/other/Thing"),
        place_from_book("astro.pdf", "422"),
        place_from_wiki_url("http://k/content/wikipedia_en_all_nopic_2026-06/Clyde_Tombaugh"),
    ]
    score = score_search(question([BOOK, ARTICLE]), places)

    assert score.source_ranks == [2, 3]
    assert score.hit(1) is False and score.hit(2) is True
    assert score.recall(2) == 0.5 and score.recall(3) == 1.0
    assert score.fact_coverage(2) == 2 / 3 and score.fact_coverage(3) == 1.0
    assert score.mrr == 0.5
    assert score.recall(8, kind="book") == 1.0
    assert score.recall(2, kind="article") == 0.0


def test_a_source_that_is_not_found_has_no_rank():
    score = score_search(question([BOOK]), [place_from_wiki_url("http://k/content/z/A")])

    assert score.source_ranks == [None]
    assert score.hit(8) is False and score.mrr == 0.0 and score.fact_coverage(8) == 0.0


def test_a_question_without_sources_has_no_search_score():
    score = score_search(question([], type="no_answer", key_facts=()), [place_from_wiki_url("http://k/content/z/A")])

    assert score.applies is False
    assert score.hit(8) is None and score.mrr is None and score.fact_coverage(8) is None


def test_recall_of_a_kind_is_none_when_the_question_has_no_source_of_that_kind():
    score = score_search(question([BOOK]), [place_from_book("astro.pdf", "422")])

    assert score.recall(8, kind="article") is None
