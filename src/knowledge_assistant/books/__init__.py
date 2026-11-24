"""Reading the books in the library: PDF, EPUB, DOCX and TXT.

`read_book` reads one file and raises BookSkipped, with the reason, when the file
cannot be used. `read_library` reads a whole folder and never stops for one bad
file: each file gives a Book or a SkippedFile.
"""

from collections.abc import Iterator
from pathlib import Path

from knowledge_assistant.books.catalog import Catalog, CatalogError, load_catalog
from knowledge_assistant.books.docx import read_docx
from knowledge_assistant.books.epub import read_epub
from knowledge_assistant.books.model import Book, BookSkipped, SkippedFile, Unit
from knowledge_assistant.books.pdf import read_pdf
from knowledge_assistant.books.plain import read_text_file

__all__ = [
    "Book",
    "BookSkipped",
    "Catalog",
    "CatalogError",
    "LibraryError",
    "SkippedFile",
    "Unit",
    "load_catalog",
    "read_book",
    "read_library",
]

READERS = {".pdf": read_pdf, ".epub": read_epub, ".docx": read_docx, ".txt": read_text_file}
SUPPORTED = "PDF, EPUB, DOCX, TXT"


class LibraryError(Exception):
    """The books folder itself cannot be read."""


def read_book(path: Path) -> Book:
    reader = READERS.get(path.suffix.lower())
    if reader is None:
        if path.suffix.lower() == ".doc":
            raise BookSkipped("unsupported format .doc: save it as DOCX")
        raise BookSkipped(f"unsupported format {path.suffix or '(no extension)'} (supported: {SUPPORTED})")
    return reader(path)


def _is_hidden(path: Path, root: Path) -> bool:
    return any(part.startswith(".") for part in path.relative_to(root).parts)


def _read_all(root: Path, catalog: Catalog, catalog_root: Path) -> Iterator[Book | SkippedFile]:
    files = [p for p in root.rglob("*") if p.is_file() and not _is_hidden(p, root)]
    for path in sorted(files, key=lambda p: p.relative_to(root).as_posix()):
        try:
            yield catalog.apply(read_book(path), catalog_root)
        except BookSkipped as skipped:
            yield SkippedFile(path, str(skipped))
        except Exception as error:  # noqa: BLE001 - one bad file must not stop the whole run
            yield SkippedFile(path, f"could not be read ({type(error).__name__}: {error})")


def read_library(
    root: Path, catalog: Catalog | None = None, catalog_root: Path | None = None
) -> Iterator[Book | SkippedFile]:
    """Read every book under `root`, in a stable order, hidden files and folders left out.

    The catalog gives books their titles and authors. Its entries name books by their path
    under `catalog_root`, which is `root` unless a part of the library is read.
    """
    if not root.is_dir():
        raise LibraryError(f"the books folder '{root}' does not exist")
    return _read_all(root, catalog or Catalog(), catalog_root or root)
