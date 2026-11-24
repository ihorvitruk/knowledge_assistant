import time

from knowledge_assistant.passages.sentences import sentence_spans, split_sentences


def test_sentences_end_at_a_full_stop_a_question_mark_or_an_exclamation_mark():
    assert split_sentences("First sentence. Second sentence! Third one? Yes.") == [
        "First sentence.",
        "Second sentence!",
        "Third one?",
        "Yes.",
    ]


def test_a_title_before_a_name_does_not_end_a_sentence():
    assert split_sentences("Dr. Smith met Mr. Jones. They talked.") == [
        "Dr. Smith met Mr. Jones.",
        "They talked.",
    ]


def test_initials_do_not_end_a_sentence():
    assert split_sentences("J. R. R. Tolkien wrote it. Good.") == [
        "J. R. R. Tolkien wrote it.",
        "Good.",
    ]


def test_decimal_numbers_do_not_end_a_sentence():
    assert split_sentences("The pH is 7.5 at room temperature. It rises.") == [
        "The pH is 7.5 at room temperature.",
        "It rises.",
    ]


def test_latin_abbreviations_do_not_end_a_sentence():
    assert split_sentences("Use a container, e.g. a bottle. Then boil it.") == [
        "Use a container, e.g. a bottle.",
        "Then boil it.",
    ]


def test_a_reference_to_a_figure_or_a_page_does_not_end_a_sentence():
    text = "The knot is shown in fig. 4 and described on p. 12. Practise it."

    assert split_sentences(text) == [
        "The knot is shown in fig. 4 and described on p. 12.",
        "Practise it.",
    ]


def test_a_lower_case_word_after_a_full_stop_continues_the_sentence():
    assert split_sentences("Add salt, etc. and stir. Done.") == [
        "Add salt, etc. and stir.",
        "Done.",
    ]


def test_a_closing_quote_stays_with_its_sentence():
    assert split_sentences('He said "stop." Then he left.') == [
        'He said "stop."',
        "Then he left.",
    ]


def test_an_ellipsis_can_end_a_sentence():
    assert split_sentences("Wait... Then go.") == ["Wait...", "Then go."]


def test_a_blank_line_always_ends_a_sentence():
    # A heading or a list item has no full stop, but the paragraph break is a boundary.
    text = "Heading without a full stop\n\nNext paragraph. Two."

    assert split_sentences(text) == ["Heading without a full stop", "Next paragraph.", "Two."]


def test_line_breaks_inside_a_paragraph_become_spaces():
    assert split_sentences("one two\nthree four. Five.") == ["one two three four.", "Five."]


def test_text_without_a_full_stop_is_one_sentence():
    assert split_sentences("just some words") == ["just some words"]


def test_empty_text_has_no_sentences():
    assert split_sentences("") == []
    assert split_sentences("  \n\n  ") == []


def test_full_width_sentence_marks_end_a_sentence_without_a_space():
    # Chinese and Japanese text has no space after a sentence.
    assert split_sentences("A。B。") == ["A。", "B。"]


def test_a_book_sized_text_is_split_in_linear_time():
    # Every full stop here follows an abbreviation, the slowest case. An earlier version
    # copied the whole text for each one and took minutes on a real book.
    text = " ".join(["Dr. Smith went to the river."] * 60_000)  # about 1.7 million characters

    started = time.perf_counter()
    spans = sentence_spans(text)
    elapsed = time.perf_counter() - started

    assert len(spans) == 60_000
    assert elapsed < 5
