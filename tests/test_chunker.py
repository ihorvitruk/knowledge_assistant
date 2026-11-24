import pytest

from knowledge_assistant.books.model import Book, Unit
from knowledge_assistant.config import PassageSettings
from knowledge_assistant.passages import make_passages
from knowledge_assistant.passages.sentences import split_sentences


def words(texts):
    """A token counter for tests: one token per word."""
    return [len(text.split()) for text in texts]


def sentence(number: int, length: int = 10) -> str:
    """A sentence of exactly `length` words that starts with a capital and ends with a full stop."""
    return " ".join([f"S{number}"] + ["w"] * (length - 2) + ["end."])


def paragraph(count: int, length: int = 10, start: int = 1) -> str:
    return " ".join(sentence(start + i, length) for i in range(count))


def book(units, fmt="epub", title="The Title", author="An Author") -> Book:
    from pathlib import Path

    return Book(Path(f"books/book.{fmt}"), fmt, title, author, tuple(units))


def section(label: str, text: str) -> Unit:
    return Unit("section", label, text)


def settings(target=100, overlap=20, minimum=30) -> PassageSettings:
    return PassageSettings(target_tokens=target, overlap_tokens=overlap, min_tokens=minimum)


# --- packing -------------------------------------------------------------------


def test_passages_are_filled_up_to_the_target_without_going_over():
    passages = make_passages(book([section("A", paragraph(30))]), words, settings())

    assert len(passages) > 1
    assert all(p.tokens <= 100 for p in passages)
    assert passages[0].tokens >= 90  # a passage is not closed early


def test_a_passage_always_ends_where_a_sentence_ends():
    passages = make_passages(book([section("A", paragraph(30))]), words, settings())

    assert all(p.text.endswith("end.") for p in passages)


def test_the_end_of_one_passage_is_repeated_at_the_start_of_the_next():
    passages = make_passages(book([section("A", paragraph(30))]), words, settings(overlap=20))

    # 20 tokens of overlap is the last two sentences of 10 words
    assert split_sentences(passages[1].text)[:2] == split_sentences(passages[0].text)[-2:]


def test_without_overlap_no_sentence_is_repeated():
    passages = make_passages(book([section("A", paragraph(30))]), words, settings(overlap=0))

    sentences = [s for p in passages for s in split_sentences(p.text)]
    assert len(sentences) == 30 and len(set(sentences)) == 30


def test_every_sentence_of_the_text_appears_in_some_passage():
    text = paragraph(30)
    passages = make_passages(book([section("A", text)]), words, settings())

    joined = " ".join(p.text for p in passages)
    assert all(f"S{n} " in joined for n in range(1, 31))


def test_a_sentence_longer_than_the_target_is_split():
    long_sentence = " ".join(["word"] * 250) + "."

    passages = make_passages(book([section("A", long_sentence)]), words, settings(target=100))

    assert len(passages) == 3
    assert all(p.tokens <= 105 for p in passages)


def test_a_short_tail_is_joined_to_the_passage_before_it():
    # 25 sentences of 10 words: two full passages of 10 sentences, and a tail of 5.
    passages = make_passages(book([section("A", paragraph(25))]), words, settings(overlap=0, minimum=60))

    assert len(passages) == 2
    assert passages[-1].text.endswith("S25 " + " ".join(["w"] * 8) + " end.")


def test_a_short_unit_is_one_passage_however_short():
    passages = make_passages(book([section("A", "Boil the water. Let it cool.")]), words, settings())

    assert len(passages) == 1 and passages[0].tokens == 6


def test_paragraph_breaks_are_kept_inside_a_passage():
    text = paragraph(2) + "\n\n" + paragraph(2, start=10)

    (passage,) = make_passages(book([section("A", text)]), words, settings(target=200))

    assert "end.\n\nS10 " in passage.text
    assert "end. S2 " in passage.text  # within a paragraph, sentences are joined by a space


def test_the_token_count_of_a_passage_is_counted_on_its_final_text():
    passages = make_passages(book([section("A", paragraph(30))]), words, settings())

    assert all(p.tokens == len(p.text.split()) for p in passages)


# --- where a passage comes from ---------------------------------------------------


def test_a_passage_carries_the_citation_details_of_its_book():
    (passage,) = make_passages(book([section("A", "One. Two.")], title="Real Title", author="Jane"), words, settings())

    assert passage.title == "Real Title"
    assert passage.author == "Jane"
    assert passage.book.name == "book.epub"
    assert passage.index == 0


def test_passages_are_numbered_in_order():
    passages = make_passages(book([section("A", paragraph(30))]), words, settings())

    assert [p.index for p in passages] == list(range(len(passages)))


def test_sections_are_never_mixed_and_keep_their_heading_trail():
    units = [section("One", paragraph(3)), section("One > Sub", paragraph(3, start=10))]

    passages = make_passages(book(units), words, settings(target=200))

    assert [(p.kind, p.location) for p in passages] == [("section", "One"), ("section", "One > Sub")]
    assert "S10 " not in passages[0].text


def test_a_text_file_has_no_location():
    unit = Unit("file", "", paragraph(3))

    (passage,) = make_passages(book([unit], fmt="txt"), words, settings(target=200))

    assert (passage.kind, passage.location) == ("file", "")


def pdf_pages(*texts: str) -> list[Unit]:
    return [Unit("page", str(n), text) for n, text in enumerate(texts, start=1)]


def test_a_pdf_passage_names_its_page():
    pages = pdf_pages(paragraph(3), paragraph(3, start=10))

    passages = make_passages(book(pages, fmt="pdf"), words, settings(target=30, overlap=0, minimum=0))

    assert passages[0].kind == "page"
    assert passages[0].location == "1"
    assert passages[-1].location == "2"


def test_a_passage_that_crosses_a_page_names_both_pages():
    pages = pdf_pages(paragraph(3), paragraph(3, start=10))

    passages = make_passages(book(pages, fmt="pdf"), words, settings(target=45, overlap=0, minimum=0))

    assert any(p.location == "1-2" for p in passages)


def test_a_sentence_that_continues_on_the_next_page_is_kept_whole():
    pages = pdf_pages("First one. The second sentence starts here and", "ends on the next page. Third one.")

    (passage,) = make_passages(book(pages, fmt="pdf"), words, settings(target=200))

    assert "The second sentence starts here and ends on the next page." in passage.text
    assert passage.location == "1-2"


def test_lines_of_a_pdf_page_are_joined_and_hyphenated_words_are_repaired():
    pages = pdf_pages("The water must be boiled for ten min-\nutes before it is safe.\nThen let it cool.")

    (passage,) = make_passages(book(pages, fmt="pdf"), words, settings(target=200))

    assert passage.text == "The water must be boiled for ten minutes before it is safe. Then let it cool."


def test_a_hyphen_before_a_capital_letter_is_kept():
    pages = pdf_pages("This is the Anglo-\nSaxon way. Next sentence.")

    (passage,) = make_passages(book(pages, fmt="pdf"), words, settings(target=200))

    assert "Anglo-Saxon way." in passage.text


# --- settings --------------------------------------------------------------------


def test_the_overlap_must_be_smaller_than_the_target():
    with pytest.raises(ValueError, match="overlap"):
        PassageSettings(target_tokens=100, overlap_tokens=100)


def test_the_target_must_be_positive():
    with pytest.raises(ValueError):
        PassageSettings(target_tokens=0)


def test_a_book_without_text_gives_no_passages():
    assert make_passages(book([]), words, settings()) == []
