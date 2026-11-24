from pathlib import Path

import pytest
from builders import (
    ADOBE_DRM,
    FONT_OBFUSCATION,
    encryption_xml,
    make_epub,
)

from knowledge_assistant.books import BookSkipped, read_book

SAMPLE = Path(__file__).parent / "fixtures" / "sample.epub"


def labels(book) -> list[str]:
    return [unit.label for unit in book.units]


# --- a real EPUB, made by pandoc ----------------------------------------------


def test_a_real_epub_gives_its_metadata_and_its_sections():
    book = read_book(SAMPLE)

    assert book.format == "epub"
    assert book.title == "Sample Survival Book"
    assert book.author == "Jane Author"
    assert labels(book) == [
        "Sample Survival Book",
        "First chapter",
        "First chapter > A section inside the first chapter",
        "Second chapter",
    ]


def test_a_real_epub_keeps_paragraphs_lists_and_tables():
    book = read_book(SAMPLE)
    by_label = {unit.label: unit.text for unit in book.units}

    assert "A bowline makes a fixed loop" in by_label["First chapter"]
    section = by_label["First chapter > A section inside the first chapter"]
    assert "Tie the rabbit hole." in section and "Pass the rabbit around the tree." in section
    second = by_label["Second chapter"]
    assert "Boil water for one minute" in second
    assert "Boiling" in second and "1 minute" in second


# --- the structure of an EPUB ---------------------------------------------------


def test_chapters_are_read_in_spine_order(tmp_path):
    epub = make_epub(
        tmp_path / "b.epub", ["<h1>One</h1><p>first</p>", "<h1>Two</h1><p>second</p>"]
    )

    book = read_book(epub)

    assert labels(book) == ["One", "Two"]
    assert [unit.text for unit in book.units] == ["first", "second"]


def test_the_navigation_document_is_not_part_of_the_text(tmp_path):
    epub = make_epub(tmp_path / "b.epub", ["<h1>One</h1><p>first</p>"], nav_text="NAV-ONLY-TEXT")

    book = read_book(epub)

    assert all("NAV-ONLY-TEXT" not in unit.text for unit in book.units)


def test_scripts_styles_and_the_page_title_are_ignored(tmp_path):
    body = '<h1>One</h1><script>var x = "SCRIPT-TEXT";</script><p>visible</p>'
    book = read_book(make_epub(tmp_path / "b.epub", [body]))

    assert book.units[0].text == "visible"


def test_text_before_the_first_heading_has_an_empty_label(tmp_path):
    book = read_book(make_epub(tmp_path / "b.epub", ["<p>Preface text</p><h1>One</h1><p>body</p>"]))

    assert labels(book) == ["", "One"]
    assert book.units[0].text == "Preface text"


def test_only_top_headings_split_the_text(tmp_path):
    body = "<h1>One</h1><h3>Deep heading</h3><p>text</p>"
    book = read_book(make_epub(tmp_path / "b.epub", [body]))

    assert labels(book) == ["One"]
    assert "Deep heading" in book.units[0].text and "text" in book.units[0].text


def test_a_section_continues_into_the_next_file(tmp_path):
    # A long chapter is often split over several files; the text carries on.
    book = read_book(make_epub(tmp_path / "b.epub", ["<h1>One</h1><p>part a</p>", "<p>part b</p>"]))

    assert labels(book) == ["One"]
    assert book.units[0].text == "part a\n\npart b"


def test_paragraphs_are_separated_by_a_blank_line_and_spaces_are_collapsed(tmp_path):
    book = read_book(make_epub(tmp_path / "b.epub", ["<h1>One</h1><p>one \n   two</p><p>three</p>"]))

    assert book.units[0].text == "one two\n\nthree"


def test_entities_and_unicode_are_decoded(tmp_path):
    book = read_book(make_epub(tmp_path / "b.epub", ["<h1>One</h1><p>Fish &amp; chips caf&eacute; ü</p>"]))

    assert book.units[0].text == "Fish & chips café ü"


def test_a_missing_author_is_none(tmp_path):
    book = read_book(make_epub(tmp_path / "b.epub", ["<h1>One</h1><p>x</p>"], author=""))

    assert book.author is None


# --- files that cannot be read ----------------------------------------------------


def test_an_epub_with_drm_is_skipped_and_says_why(tmp_path):
    epub = make_epub(tmp_path / "b.epub", ["<p>x</p>"], encryption_xml=encryption_xml(ADOBE_DRM))

    with pytest.raises(BookSkipped, match="DRM"):
        read_book(epub)


def test_font_obfuscation_is_not_drm(tmp_path):
    epub = make_epub(
        tmp_path / "b.epub", ["<h1>One</h1><p>x</p>"], encryption_xml=encryption_xml(FONT_OBFUSCATION)
    )

    assert read_book(epub).units[0].text == "x"


def test_a_file_that_is_not_a_zip_is_skipped(tmp_path):
    file = tmp_path / "b.epub"
    file.write_text("plain text, not a zip")

    with pytest.raises(BookSkipped, match="not a valid EPUB"):
        read_book(file)


def test_a_zip_without_a_container_file_is_skipped(tmp_path):
    epub = make_epub(tmp_path / "b.epub", ["<p>x</p>"], container_xml=None)

    with pytest.raises(BookSkipped, match="not a valid EPUB"):
        read_book(epub)


def test_an_epub_with_no_text_is_skipped(tmp_path):
    with pytest.raises(BookSkipped, match="no text"):
        read_book(make_epub(tmp_path / "b.epub", ["<p></p>"]))
