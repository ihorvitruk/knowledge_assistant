"""Score the search: are the sources found by hand among the top passages? (story 6.2, rules in `evals/README.md`)

The ranking is a list of places, best first. A place is a book page range or an article; it matches a source of
the reference when it is the same book with overlapping pages, or the same article. Everything is computed from
the rank of the first matching passage of each source, so any k can be asked of a saved run.
"""

import re
import urllib.parse
from dataclasses import dataclass

from knowledge_assistant.evals.questions import Question, SourceRef


@dataclass(frozen=True)
class Place:
    kind: str  # "book" or "article"
    book: str | None = None
    first_page: int | None = None
    last_page: int | None = None  # None for both pages when the passage has no page (a chapter of an EPUB)
    zim: str | None = None
    path: str | None = None

    def matches(self, source: SourceRef) -> bool:
        if self.kind != source.kind:
            return False
        if self.kind == "article":
            return (self.zim, self.path) == (source.zim, source.path)
        if self.book != source.book or self.first_page is None or self.last_page is None:
            return False
        return self.first_page <= source.pages[1] and self.last_page >= source.pages[0]


def place_from_book(book: str, location: str) -> Place:
    """A book passage: `location` is a page ("422") or a range ("6-7"); anything else has no page."""
    found = re.fullmatch(r"\s*(\d+)\s*(?:-\s*(\d+))?\s*", location or "")
    if not found:
        return Place("book", book=book)
    first = int(found.group(1))
    return Place("book", book=book, first_page=first, last_page=int(found.group(2) or first))


def place_from_wiki_url(url: str) -> Place:
    """An article passage: its link is `.../content/<zim>/<path>`, possibly with a `#section` and percent-encoding."""
    rest = url.split("/content/", 1)[-1].split("#", 1)[0].split("?", 1)[0]
    zim, _, path = rest.partition("/")
    return Place("article", zim=urllib.parse.unquote(zim), path=urllib.parse.unquote(path))


@dataclass
class SearchScore:
    applies: bool  # False for a question with no sources: the search has nothing to find
    kinds: list[str]  # the kind of each source of the question, in order
    facts_of: list[tuple[int, ...]]  # the key facts each source holds
    fact_count: int
    source_ranks: list[int | None]  # for each source, the place (from 1) of the first passage that matches it

    def _found(self, k: int) -> list[bool]:
        return [rank is not None and rank <= k for rank in self.source_ranks]

    def hit(self, k: int) -> bool | None:
        """At least one source is among the top k."""
        return any(self._found(k)) if self.applies else None

    def recall(self, k: int, kind: str | None = None) -> float | None:
        """The share of the sources (of one kind, if given) that are among the top k."""
        found = [f for f, source_kind in zip(self._found(k), self.kinds, strict=True) if kind in (None, source_kind)]
        return sum(found) / len(found) if found else None

    def fact_coverage(self, k: int) -> float | None:
        """The share of key facts held by at least one source among the top k."""
        if not self.applies or not self.fact_count:
            return None
        covered = {n for found, facts in zip(self._found(k), self.facts_of, strict=True) if found for n in facts}
        return len(covered) / self.fact_count

    @property
    def mrr(self) -> float | None:
        """1 / the place of the first matching passage, 0 when none is found."""
        if not self.applies:
            return None
        ranks = [r for r in self.source_ranks if r is not None]
        return 1 / min(ranks) if ranks else 0.0


def score_search(question: Question, places: list[Place]) -> SearchScore:
    ranks = [next((n for n, place in enumerate(places, start=1) if place.matches(s)), None) for s in question.sources]
    return SearchScore(
        applies=bool(question.sources),
        kinds=[s.kind for s in question.sources],
        facts_of=[s.facts for s in question.sources],
        fact_count=len(question.key_facts),
        source_ranks=ranks,
    )
