from pathlib import Path

import pytest
from builders import make_pdf, make_protected_pdf

from knowledge_assistant.books import BookSkipped, read_book
from knowledge_assistant.books.model import clean_text
from knowledge_assistant.books.pdf import page_text


def write(path: str, data: bytes) -> Path:
    file = Path(path)
    file.write_bytes(data)
    return file


def test_the_text_is_read_page_by_page_with_page_numbers():
    pdf = write("book.pdf", make_pdf(["Alpha line one\nAlpha line two", "", "Gamma"]))

    book = read_book(pdf)

    assert book.format == "pdf"
    # The empty page 2 has no unit, but page 3 keeps its own number.
    assert [(unit.kind, unit.label) for unit in book.units] == [("page", "1"), ("page", "3")]
    assert book.units[0].text == "Alpha line one\nAlpha line two"
    assert book.units[1].text == "Gamma"


def test_page_text_uses_plain_line_breaks():
    book = read_book(write("book.pdf", make_pdf(["one\ntwo"])))

    assert "\r" not in book.units[0].text


def test_the_title_and_author_come_from_the_file_when_it_has_them():
    pdf = write("file-name.pdf", make_pdf(["Some text"], title="The Real Title", author="An Author"))

    book = read_book(pdf)

    assert book.title == "The Real Title"
    assert book.author == "An Author"


def test_without_a_title_the_file_name_is_used():
    book = read_book(write("my-survival-guide.pdf", make_pdf(["Some text"])))

    assert book.title == "my-survival-guide"
    assert book.author is None


def test_a_scan_with_no_text_layer_is_skipped_and_says_why():
    pdf = write("scan.pdf", make_pdf(["", "", ""]))

    with pytest.raises(BookSkipped) as skipped:
        read_book(pdf)

    assert "no text layer" in str(skipped.value)
    assert "scan" in str(skipped.value)


def test_a_book_that_is_mostly_pages_without_text_is_skipped():
    pdf = write("mostly-scan.pdf", make_pdf(["Cover page text"] + [""] * 19))

    with pytest.raises(BookSkipped, match="no text layer"):
        read_book(pdf)


def test_a_book_with_some_empty_pages_is_still_read():
    pdf = write("book.pdf", make_pdf(["Text one", "", "Text three", "", "Text five"]))

    assert len(read_book(pdf).units) == 3


def test_a_password_protected_pdf_is_skipped_and_says_why():
    pdf = write("locked.pdf", make_protected_pdf(["Hidden text"]))

    with pytest.raises(BookSkipped, match="password"):
        read_book(pdf)


def test_a_file_that_is_not_a_pdf_is_skipped():
    pdf = write("broken.pdf", b"this is not a pdf at all")

    with pytest.raises(BookSkipped, match="not a valid PDF"):
        read_book(pdf)


def test_control_characters_from_broken_fonts_are_removed():
    # Real PDFs have running headers like "Sept\x14\x1b" from badly encoded fonts.
    assert clean_text("Sept\x14\x1bember\nnext\tline") == "September\nnext\tline"


def test_clean_text_trims_line_ends_and_uses_plain_line_breaks():
    assert clean_text("a  \r\nb \n\n\n\nc") == "a\nb\n\nc"


def test_a_hyphen_that_pdfium_marks_with_a_special_character_is_put_back():
    # PDFium writes the hyphen of "self-aid" at a line break as U+FFFE and drops the line break.
    assert page_text("a self\ufffeaid kit and free\ufffebody diagrams") == "a self-aid kit and free-body diagrams"
