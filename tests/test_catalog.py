from pathlib import Path

import pytest
from builders import make_docx, make_epub, make_pdf

from knowledge_assistant.books import Book, SkippedFile, Unit, read_book, read_library
from knowledge_assistant.books.catalog import Catalog, CatalogError, load_catalog

ROOT = Path("books")


def book(path: str, title: str = "From the file", author: str | None = None, **provenance) -> Book:
    return Book(ROOT / path, "pdf", title, author, (Unit("page", "1", "text"),), **provenance)


def catalog(text: str) -> Catalog:
    Path("catalog.toml").write_text(text)
    return load_catalog(Path("catalog.toml"))


# --- applying entries ------------------------------------------------------------


def test_an_entry_sets_the_title_and_the_author_of_one_book():
    entries = catalog('["a.pdf"]\ntitle = "Real Title"\nauthor = "Real Author"\n')

    result = entries.apply(book("a.pdf"), ROOT)

    assert (result.title, result.author) == ("Real Title", "Real Author")
    assert (result.title_from, result.author_from) == ("catalog", "catalog")


def test_a_book_without_an_entry_is_left_as_it_is():
    entries = catalog('["a.pdf"]\ntitle = "Real Title"\n')
    original = book("b.pdf", "Own title", "Own author", title_from="metadata", author_from="metadata")

    assert entries.apply(original, ROOT) == original


def test_an_entry_with_only_an_author_keeps_the_title_of_the_file():
    entries = catalog('["a.pdf"]\nauthor = "Real Author"\n')

    result = entries.apply(book("a.pdf", "Own title", title_from="metadata"), ROOT)

    assert result.title == "Own title" and result.title_from == "metadata"
    assert result.author == "Real Author" and result.author_from == "catalog"


def test_an_entry_can_name_every_file_of_a_folder_with_a_pattern():
    entries = catalog('["guide/*.pdf"]\nauthor = "The Agency"\n')

    assert entries.apply(book("guide/chap1.pdf"), ROOT).author == "The Agency"
    assert entries.apply(book("guide/deep/chap2.pdf"), ROOT).author == "The Agency"
    assert entries.apply(book("other/chap1.pdf"), ROOT).author is None


def test_a_later_entry_overrides_an_earlier_one_field_by_field():
    entries = catalog(
        '["guide/*.pdf"]\ntitle = "The Guide"\nauthor = "The Agency"\n\n'
        '["guide/chap7.pdf"]\ntitle = "The Guide, chapter 7"\n'
    )

    chapter = entries.apply(book("guide/chap7.pdf"), ROOT)
    other = entries.apply(book("guide/chap1.pdf"), ROOT)

    assert (chapter.title, chapter.author) == ("The Guide, chapter 7", "The Agency")
    assert (other.title, other.author) == ("The Guide", "The Agency")


def test_a_book_outside_the_root_is_left_alone():
    entries = catalog('["*"]\ntitle = "X"\n')
    outside = Book(Path("elsewhere/a.pdf"), "pdf", "Own", None, ())

    assert entries.apply(outside, ROOT) == outside


def test_patterns_match_upper_and_lower_case_exactly():
    entries = catalog('["A.pdf"]\ntitle = "X"\n')

    assert entries.apply(book("a.pdf"), ROOT).title == "From the file"


# --- loading ---------------------------------------------------------------------


def test_a_missing_catalog_file_is_an_empty_catalog():
    entries = load_catalog(Path("nowhere/catalog.toml"))

    assert not entries.exists
    assert entries.apply(book("a.pdf"), ROOT) == book("a.pdf")


def test_a_catalog_that_is_not_valid_toml_names_the_file_and_the_line():
    with pytest.raises(CatalogError) as error:
        catalog('["a.pdf"\ntitle = "X"\n')

    assert "catalog.toml" in str(error.value)
    assert "line" in str(error.value)


def test_a_typo_in_a_key_is_an_error_that_names_the_entry():
    with pytest.raises(CatalogError) as error:
        catalog('["a.pdf"]\ntitel = "X"\n')

    message = str(error.value)
    assert "a.pdf" in message and "titel" in message


def test_a_title_that_is_not_text_is_an_error():
    with pytest.raises(CatalogError, match="title"):
        catalog('["a.pdf"]\ntitle = 42\n')


def test_an_empty_title_is_an_error():
    with pytest.raises(CatalogError, match="title"):
        catalog('["a.pdf"]\ntitle = ""\n')


def test_a_value_outside_any_entry_is_an_error():
    # A forgotten table heading: the line belongs to no book.
    with pytest.raises(CatalogError, match="title"):
        catalog('title = "X"\n')


def test_patterns_that_match_no_file_are_found():
    entries = catalog('["a.pdf"]\ntitle = "A"\n\n["gone.pdf"]\ntitle = "B"\n\n["guide/*.pdf"]\nauthor = "C"\n')

    assert entries.unmatched(["a.pdf", "guide/x.pdf"]) == ["gone.pdf"]


# --- where a title comes from ------------------------------------------------------


def test_a_pdf_title_from_the_file_is_marked_as_metadata(tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(make_pdf(["text"], title="The Title", author="The Author"))

    result = read_book(pdf)

    assert (result.title_from, result.author_from) == ("metadata", "metadata")


def test_a_pdf_without_a_title_is_marked_as_using_the_file_name(tmp_path):
    pdf = tmp_path / "x.pdf"
    pdf.write_bytes(make_pdf(["text"]))

    result = read_book(pdf)

    assert (result.title_from, result.author_from) == ("file name", "none")


def test_epub_and_docx_titles_are_marked_the_same_way(tmp_path):
    epub = read_book(make_epub(tmp_path / "x.epub", ["<h1>One</h1><p>text</p>"], title="T", author=""))
    docx = read_book(make_docx(tmp_path / "x.docx", [("", "text")]))

    assert (epub.title_from, epub.author_from) == ("metadata", "none")
    assert (docx.title_from, docx.author_from) == ("file name", "none")


def test_a_text_file_uses_its_file_name(tmp_path):
    text = tmp_path / "notes.txt"
    text.write_text("hello")

    assert read_book(text).title_from == "file name"


# --- in the library -----------------------------------------------------------------


def test_the_catalog_is_applied_to_every_book_of_the_library():
    Path("books/guide").mkdir(parents=True)
    Path("books/a.txt").write_text("hello")
    Path("books/guide/c.txt").write_text("hello")
    Path("books/broken.pdf").write_bytes(b"not a pdf")
    entries = catalog('["a.txt"]\ntitle = "Book A"\n\n["guide/*"]\nauthor = "The Agency"\n')

    results = {item.path.name: item for item in read_library(ROOT, entries)}

    assert results["a.txt"].title == "Book A"
    assert results["c.txt"].author == "The Agency"
    assert isinstance(results["broken.pdf"], SkippedFile)


def test_the_catalog_can_name_books_relative_to_another_folder():
    Path("books/guide").mkdir(parents=True)
    Path("books/guide/c.txt").write_text("hello")
    entries = catalog('["guide/c.txt"]\ntitle = "Chapter C"\n')

    (item,) = read_library(ROOT / "guide", entries, catalog_root=ROOT)

    assert item.title == "Chapter C"


def test_the_example_catalog_is_valid_and_explains_itself():
    example = Path(__file__).parent.parent / "library" / "catalog.example.toml"

    entries = load_catalog(example)

    assert entries.exists and len(entries.entries) == 3
    assert "title" in example.read_text() and "author" in example.read_text()
