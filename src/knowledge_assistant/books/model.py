"""The shapes every book reader produces, and the cleaning they share."""

import re
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

# Control characters except tab and line feed. Real PDFs contain them in running
# headers whose font is badly encoded, for example "Sept\x14\x1bember".
CONTROL_CHARACTERS = re.compile(r"[\x00-\x08\x0b\x0c\x0e-\x1f\x7f]")


class BookSkipped(Exception):
    """A file that cannot be used as a book. The message says why, in plain words."""


@dataclass(frozen=True)
class Unit:
    """One piece of a book that has an address a citation can use.

    kind  "page" for a PDF page, "section" for the part of an EPUB or DOCX under a
          heading, "file" for a whole text file
    label the page number, the heading trail ("Chapter 1 > Water"), or ""
    """

    kind: str
    label: str
    text: str


@dataclass(frozen=True)
class Book:
    path: Path
    format: str  # "pdf", "epub", "docx" or "txt"
    title: str  # from the file, or the file name when the file has none
    author: str | None
    units: tuple[Unit, ...]
    removed_lines: int = 0  # running headers and footers taken out of the pages
    title_from: str = "file name"  # "metadata" (the file knows it), "catalog" or "file name"
    author_from: str = "none"  # "metadata", "catalog" or "none"

    @property
    def characters(self) -> int:
        return sum(len(unit.text) for unit in self.units)


@dataclass(frozen=True)
class SkippedFile:
    path: Path
    reason: str


def clean_text(text: str) -> str:
    """Plain line breaks, no control characters, no trailing spaces, at most one blank line."""
    text = text.replace("\r\n", "\n").replace("\r", "\n")
    text = CONTROL_CHARACTERS.sub("", text)
    text = "\n".join(line.rstrip() for line in text.split("\n"))
    text = re.sub(r"\n{3,}", "\n\n", text)
    return text.strip()


@dataclass(frozen=True)
class Block:
    """A heading or a paragraph, in reading order. `level` is None for a paragraph."""

    level: int | None
    text: str


def units_from_blocks(blocks: Iterable[Block], *, split_level: int = 2) -> list[Unit]:
    """Cut a stream of blocks into units at the headings of level `split_level` or higher.

    The label of a unit is the trail of headings above it, so a section is
    addressed as "Chapter 1 > Water". Deeper headings stay in the text. Text
    before the first heading gets an empty label.
    """
    units: list[Unit] = []
    trail: list[tuple[int, str]] = []
    label = ""
    paragraphs: list[str] = []

    def close_unit() -> None:
        text = "\n\n".join(paragraphs).strip()
        if text:
            units.append(Unit("section", label, text))
        paragraphs.clear()

    for block in blocks:
        text = block.text.strip()
        if not text:
            continue
        if block.level is not None and block.level <= split_level:
            close_unit()
            while trail and trail[-1][0] >= block.level:
                trail.pop()
            trail.append((block.level, text))
            label = " > ".join(heading for _, heading in trail)
        else:
            paragraphs.append(text)
    close_unit()
    return units
