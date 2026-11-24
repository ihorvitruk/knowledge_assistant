"""The lines that `knowledge_assistant passages` prints."""

import statistics
from pathlib import Path

from knowledge_assistant.passages.chunker import Passage

SENTENCE_END = (".", "!", "?", "…", "。", "！", "？")
CLOSERS = "\"'’”)]}»"


def header() -> str:
    return f"{'status':<7}{'passages':>10}{'tokens':>12}  file"


def book_line(root: Path, path: Path, passages: list[Passage]) -> str:
    name = path.relative_to(root).as_posix() if path.is_relative_to(root) else path.name
    return f"{'ok':<7}{len(passages):>10,}{sum(p.tokens for p in passages):>12,}  {name}"


def citation_text(title: str, author: str | None, kind: str, location: str, file_name: str) -> str:
    """How a source line under an answer names a passage."""
    where = ""
    if kind == "page":
        where = f"p. {location}" if "-" not in location else f"pp. {location}"
    elif location:
        where = f"section: {location}"
    parts = [f'"{title}"']
    if author:
        parts.append(author)
    if where:
        parts.append(where)
    return f"{', '.join(parts)} (file: {file_name})"


def citation(passage: Passage) -> str:
    return citation_text(passage.title, passage.author, passage.kind, passage.location, passage.book.name)


def sample_lines(position: int, total: int, passage: Passage) -> list[str]:
    return [
        "",
        f"--- passage {position + 1:,} of {total:,} | {passage.tokens} tokens",
        f"cite as: {citation(passage)}",
        passage.text,
    ]


def _ends_a_sentence(text: str) -> bool:
    return text.rstrip(CLOSERS).endswith(SENTENCE_END)


def summary_lines(
    books: int, skipped: int, passages: list[Passage], removed_lines: int, seconds: float
) -> list[str]:
    book_word = "book" if books == 1 else "books"
    lines = [f"{books:,} {book_word}, {skipped:,} skipped, {len(passages):,} passages"]
    if passages:
        sizes = sorted(p.tokens for p in passages)
        p95 = sizes[min(len(sizes) - 1, int(len(sizes) * 0.95))]
        lines.append(
            f"tokens per passage: min {sizes[0]}, median {int(statistics.median(sizes))}, "
            f"95th percentile {p95}, max {sizes[-1]}"
        )
        ending = sum(_ends_a_sentence(p.text) for p in passages)
        lines.append(
            f"passages that end with . ? or !: {100 * ending / len(passages):.1f}% "
            "(the others end in a heading, a list item or a table)"
        )
    lines.append(f"running header and footer lines removed from PDF pages: {removed_lines:,}")
    lines.append(f"took {seconds:.1f} s")
    return lines
