"""An article of a ZIM file turned into passages, like a book (ADR 0004, ADR 0006).

The HTML is turned into headings and paragraphs by the reader the books use, cut into sections, and the
sections are packed into passages of the same size. The parts that are not text for a reader (the lists
at the end of an article, the licence line) are left out.
"""

from dataclasses import dataclass
from pathlib import Path

from knowledge_assistant.books.htmlblocks import parse_html_blocks
from knowledge_assistant.books.model import Book, units_from_blocks
from knowledge_assistant.config import PassageSettings
from knowledge_assistant.passages import TokenCounter, make_passages

# Sections at the end of an article that list things and say nothing a passage could answer with.
LEFT_OUT_SECTIONS = {
    "see also", "references", "external links", "further reading", "notes", "footnotes", "bibliography",
    "sources", "citations", "works cited", "gallery",
}  # fmt: skip
LICENCE_LINES = ("This article is issued from",)
SPLIT_LEVEL = 3  # sections are cut at h2 and h3, so a passage is about one thing


@dataclass(frozen=True)
class WikiPassage:
    zim: str  # the title of the ZIM: "Wikipedia"
    title: str  # the article
    section: str  # the trail of headings inside the article: "Water > Safety", or "" for the start
    text: str
    tokens: int
    url: str  # the article on the local kiwix-serve
    index: int  # the number of the passage in its article, from 0


def _section(label: str, title: str) -> str:
    """The trail of a unit without the title of the article, which is its first part."""
    parts = [part.strip() for part in label.split(" > ")]
    if parts and parts[0] == title:
        parts = parts[1:]
    return " > ".join(parts)


def article_passages(
    *,
    zim: str,
    title: str,
    url: str,
    html: str,
    count_tokens: TokenCounter,
    settings: PassageSettings,
) -> list[WikiPassage]:
    blocks = [b for b in parse_html_blocks(html) if not b.text.startswith(LICENCE_LINES)]
    heading = next((b.text for b in blocks if b.level == 1), title)
    units = [
        unit
        for unit in units_from_blocks(blocks, split_level=SPLIT_LEVEL)
        if (_section(unit.label, heading).split(" > ")[0].casefold() not in LEFT_OUT_SECTIONS)
    ]
    book = Book(path=Path(title), format="html", title=title, author=None, units=tuple(units))
    return [
        WikiPassage(zim, title, _section(p.location, heading), p.text, p.tokens, url, p.index)
        for p in make_passages(book, count_tokens, settings)
    ]
