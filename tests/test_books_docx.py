from pathlib import Path

import pytest
from builders import make_docx

from knowledge_assistant.books import BookSkipped, read_book

SAMPLE = Path(__file__).parent / "fixtures" / "sample.docx"


def labels(book) -> list[str]:
    return [unit.label for unit in book.units]


def test_a_real_docx_gives_its_metadata_and_its_sections():
    book = read_book(SAMPLE)

    assert book.format == "docx"
    assert book.title == "Sample Survival Book"
    assert book.author == "Jane Author"
    assert labels(book) == [
        "Sample Survival Book",
        "First chapter",
        "First chapter > A section inside the first chapter",
        "Second chapter",
    ]


def test_a_real_docx_keeps_paragraphs_lists_and_tables():
    book = read_book(SAMPLE)
    by_label = {unit.label: unit.text for unit in book.units}

    assert "A bowline makes a fixed loop" in by_label["First chapter"]
    section = by_label["First chapter > A section inside the first chapter"]
    assert "Tie the rabbit hole." in section and "Pass the rabbit around the tree." in section
    second = by_label["Second chapter"]
    assert "Boil water for one minute" in second
    assert "Boiling" in second and "1 minute" in second


def test_headings_start_new_sections_with_a_trail(tmp_path):
    docx = make_docx(
        tmp_path / "b.docx",
        [("", "Intro"), ("Heading1", "One"), ("", "Body"), ("Heading2", "Sub"), ("", "More")],
    )

    book = read_book(docx)

    assert labels(book) == ["", "One", "One > Sub"]
    assert [unit.text for unit in book.units] == ["Intro", "Body", "More"]


def test_a_new_top_heading_ends_the_trail_of_the_last_one(tmp_path):
    docx = make_docx(
        tmp_path / "b.docx",
        [
            ("Heading1", "One"),
            ("", "intro"),
            ("Heading2", "Sub"),
            ("", "x"),
            ("Heading1", "Two"),
            ("", "y"),
        ],
    )

    assert labels(read_book(docx)) == ["One", "One > Sub", "Two"]


def test_other_spellings_of_the_heading_style_are_recognised(tmp_path):
    docx = make_docx(tmp_path / "b.docx", [("heading1", "A"), ("", "x"), ("Heading 1", "B"), ("", "y")])

    assert labels(read_book(docx)) == ["A", "B"]


def test_deeper_headings_stay_in_the_text(tmp_path):
    docx = make_docx(tmp_path / "b.docx", [("Heading1", "One"), ("Heading3", "Deep"), ("", "x")])

    book = read_book(docx)

    assert labels(book) == ["One"]
    assert book.units[0].text == "Deep\n\nx"


def test_without_a_title_the_file_name_is_used(tmp_path):
    book = read_book(make_docx(tmp_path / "my-notes.docx", [("", "text")]))

    assert book.title == "my-notes"
    assert book.author is None


def test_a_file_that_is_not_a_zip_is_skipped(tmp_path):
    file = tmp_path / "b.docx"
    file.write_text("plain text, not a zip")

    with pytest.raises(BookSkipped, match="not a valid DOCX"):
        read_book(file)


def test_a_zip_without_a_document_part_is_skipped(tmp_path):
    import zipfile

    file = tmp_path / "b.docx"
    with zipfile.ZipFile(file, "w") as archive:
        archive.writestr("hello.txt", "hi")

    with pytest.raises(BookSkipped, match="not a valid DOCX"):
        read_book(file)


def test_a_docx_with_no_text_is_skipped(tmp_path):
    with pytest.raises(BookSkipped, match="no text"):
        read_book(make_docx(tmp_path / "b.docx", [("", "   ")]))


def test_a_heading_without_text_of_its_own_gives_no_empty_unit(tmp_path):
    # The heading still shows in the trail of the section below it.
    docx = make_docx(tmp_path / "b.docx", [("Heading1", "One"), ("Heading2", "Sub"), ("", "x")])

    assert labels(read_book(docx)) == ["One > Sub"]
