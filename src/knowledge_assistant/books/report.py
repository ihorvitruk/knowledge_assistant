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
