"""Remove the running headers and footers that a PDF repeats on its pages.

A PDF page carries its header, its footer and its page number as ordinary text,
so they would end up in the middle of sentences that continue from page to
page. They are recognised by repetition: a short line at the top or bottom of a
page that appears, ignoring digits, on at least three pages among its
neighbours. A running title that changes with the chapter repeats among the
pages of that chapter, and headers that alternate between left and right pages
repeat every second page, so a window of neighbours catches both.

Only the first and last lines of a page are checked, and only short ones, so
text in the middle of a page is never touched.
"""

import re

from knowledge_assistant.books.model import Unit, clean_text

WINDOW = 5  # pages looked at on each side of a page
MIN_REPEATS = 3  # the page itself and at least two neighbours
EDGE_LINES = 2  # lines checked at the top and at the bottom of a page
MAX_HEADER_LENGTH = 100  # a longer line is text, not a header
BLANK_PAGE = re.compile(r"\W*this page (is )?intentionally (left )?blank\W*", re.IGNORECASE)


def _key(line: str) -> str:
    """The line with digits ignored, so "Chapter 4" and "Chapter 5" are the same header."""
    return " ".join(re.sub(r"\d+", "#", line.lower()).split())


def remove_running_headers(units: list[Unit]) -> tuple[list[Unit], int]:
    """Return the pages without their running headers and footers, and how many lines were removed."""
    if len(units) < MIN_REPEATS or any(unit.kind != "page" for unit in units):
        return units, 0

    pages = [unit.text.split("\n") for unit in units]

    # For each page, the keys of the lines at its edges.
    edge_lines: list[dict[int, str]] = []
    for lines in pages:
        filled = [i for i, line in enumerate(lines) if line.strip()]
        edges = set(filled[:EDGE_LINES] + filled[-EDGE_LINES:])
        edge_lines.append(
            {i: _key(lines[i]) for i in edges if len(lines[i].strip()) <= MAX_HEADER_LENGTH}
        )
    keys_on_page = [set(edges.values()) for edges in edge_lines]

    cleaned: list[Unit] = []
    removed = 0
    for number, (unit, lines) in enumerate(zip(units, pages, strict=True)):
        first = max(0, number - WINDOW)
        last = min(len(units), number + WINDOW + 1)
        drop = {
            index
            for index, key in edge_lines[number].items()
            if key and sum(key in keys_on_page[other] for other in range(first, last)) >= MIN_REPEATS
        }
        drop |= {i for i, line in enumerate(lines) if BLANK_PAGE.fullmatch(line.strip())}

        removed += len(drop)
        text = clean_text("\n".join(line for i, line in enumerate(lines) if i not in drop))
        if text:
            cleaned.append(Unit(unit.kind, unit.label, text))
    return cleaned, removed
