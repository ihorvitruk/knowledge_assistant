from pathlib import Path

import pytest
from builders import make_pdf

from knowledge_assistant.books import Book, LibraryError, SkippedFile, read_library


def touch(path: str, content: bytes = b"text") -> None:
    file = Path(path)
    file.parent.mkdir(parents=True, exist_ok=True)
    file.write_bytes(content)


def names(results, root: Path = Path("books")) -> list[str]:
    return [item.path.relative_to(root).as_posix() for item in results]


def test_every_file_in_every_subfolder_is_read_in_a_stable_order():
    touch("books/b.txt")
    touch("books/a/z.txt")
    touch("books/a/y.txt")

    results = list(read_library(Path("books")))

    assert names(results) == ["a/y.txt", "a/z.txt", "b.txt"]
    assert all(isinstance(item, Book) for item in results)


def test_hidden_files_and_folders_are_ignored():
    touch("books/.gitkeep", b"")
    touch("books/.DS_Store", b"x")
    touch("books/.hidden/x.txt")
    touch("books/real.txt")

    assert names(list(read_library(Path("books")))) == ["real.txt"]


def test_an_unsupported_format_is_skipped_with_a_reason():
    touch("books/cover.jpg")
    touch("books/old.doc")

    results = list(read_library(Path("books")))

    assert all(isinstance(item, SkippedFile) for item in results)
    reasons = {item.path.name: item.reason for item in results}
    assert "unsupported format" in reasons["cover.jpg"]
    assert "DOCX" in reasons["old.doc"]


def test_the_extension_may_be_in_capitals():
    touch("books/BOOK.TXT")

    (item,) = read_library(Path("books"))

    assert isinstance(item, Book)


def test_one_bad_file_does_not_stop_the_run():
    touch("books/a.txt")
    touch("books/b.pdf", b"not a pdf")
    touch("books/c.txt")

    results = list(read_library(Path("books")))

    assert [type(item).__name__ for item in results] == ["Book", "SkippedFile", "Book"]
    assert "not a valid PDF" in results[1].reason


def test_a_scanned_book_is_reported_as_skipped():
    touch("books/scan.pdf", make_pdf(["", ""]))

    (item,) = read_library(Path("books"))

    assert isinstance(item, SkippedFile)
    assert "no text layer" in item.reason


def test_a_folder_without_files_gives_nothing():
    Path("books").mkdir()

    assert list(read_library(Path("books"))) == []


def test_a_missing_folder_is_an_error_that_names_it():
    with pytest.raises(LibraryError, match="does not exist"):
        list(read_library(Path("no-such-folder")))
