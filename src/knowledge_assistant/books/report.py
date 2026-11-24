"""The lines that `knowledge_assistant books --dry-run` prints."""

from pathlib import Path

from knowledge_assistant.books.model import Book, SkippedFile

# A rough rule for text in English: about 4 characters per token. A passage in
# the index is about 400 tokens (ADR 0004). Only to give a sense of the size.
CHARACTERS_PER_TOKEN = 4
TOKENS_PER_PASSAGE = 400


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def header() -> str:
    return f"{'status':<7}{'format':<8}{'units':>7}{'characters':>13}  file"


def book_line(root: Path, book: Book) -> str:
    name = book.path.relative_to(root).as_posix()
    return f"{'ok':<7}{book.format:<8}{len(book.units):>7,}{book.characters:>13,}  {name}"


def skipped_lines(root: Path, skipped: SkippedFile) -> list[str]:
    name = skipped.path.relative_to(root).as_posix()
    kind = skipped.path.suffix.lower().lstrip(".") or "-"
    return [
        f"{'SKIP':<7}{kind:<8}{'-':>7}{'-':>13}  {name}",
        f"{'':<7}why: {skipped.reason}",
    ]


def summary_lines(books: list[Book], skipped: list[SkippedFile], seconds: float) -> list[str]:
    units = sum(len(book.units) for book in books)
    characters = sum(book.characters for book in books)
    tokens = characters // CHARACTERS_PER_TOKEN
    passages = tokens // TOKENS_PER_PASSAGE
    return [
        f"{_plural(len(books), 'book')} read, {len(skipped):,} skipped",
        f"{_plural(units, 'unit')}, {characters:,} characters; about {tokens:,} tokens, "
        f"or {passages:,} passages of {TOKENS_PER_PASSAGE} tokens (an estimate)",
        f"took {seconds:.1f} s",
    ]


# --- the catalog report -------------------------------------------------------------------


def catalog_lines_for(root: Path, book: Book) -> list[str]:
    """Two lines for a book: where its title comes from and which file; then the title and author.

    The title is never cut: chapters of one guide differ only at the end of the title.
    """
    name = book.path.relative_to(root).as_posix()
    author = book.author or "(no author)"
    return [f"[{book.title_from}] {name}", f"    {book.title} | {author}"]


def catalog_lines(
    root: Path,
    books: list[Book],
    catalog_file: Path,
    unmatched: list[str],
    unreadable: int,
    has_catalog: bool,
    fillable: int = 0,
) -> list[str]:
    from_catalog = sum(book.title_from == "catalog" for book in books)
    from_files = sum(book.title_from == "metadata" for book in books)
    from_names = sum(book.title_from == "file name" for book in books)
    from_model = sum(book.title_from == "auto" for book in books)
    title_word = "title" if from_catalog == 1 else "titles"
    lines = [
        f"{_plural(len(books), 'book')}: {from_catalog} {title_word} from the catalog, "
        f"{from_files} from the files, {from_names} from the file name"
        + (f", {from_model} found by the model" if from_model else "")
    ]
    if fillable:
        lines.append(
            f"{_plural(fillable, 'book')} can be filled in automatically: "
            "run knowledge_assistant catalog --fill"
        )
    if from_names:
        verb = "has" if from_names == 1 else "have"
        lines.append(
            f"{_plural(from_names, 'book')} {verb} no title of its own; its citations show the file name. "
            f"Add it to {catalog_file}"
        )
    for pattern in unmatched:
        lines.append(f"catalog: '{pattern}' matches no file in {root}")
    if not has_catalog:
        lines.append(
            f"no catalog file at {catalog_file}; copy {catalog_file.with_name('catalog.example.toml')} "
            "to start one"
        )
    if unreadable:
        lines.append(f"{unreadable:,} files could not be read; see: knowledge_assistant books --dry-run")
    return lines
