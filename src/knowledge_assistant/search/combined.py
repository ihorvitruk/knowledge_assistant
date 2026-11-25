"""One search over the books and Wikipedia, ranked by one reranker (ADR 0005, stories 1.4 and 2.3).

The two sources score their passages on scales that cannot be compared: the books by a rank score from
the fusion of two searches, Wikipedia by the cosine of the meaning vectors. So each source only *collects
candidates*, and the reranker (which reads the question and a passage together) gives all of them a score
on one scale. Around the reranker, the list of candidates is cleaned:

- the same text from two places is kept once (a book and Wikipedia, or Wikipedia and MDWiki);
- after the ranking, a passage that repeats the end of a better passage of the same document is skipped,
  because the passages of a section overlap (ADR 0004) and the overlap would fill several places of the top.

The keywords for Wikipedia are made by the language model while the books are searched, since neither needs the other.
If one source cannot be searched the other still answers and the result says why; if neither can, it is an error.
"""

import time
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

from knowledge_assistant.index.qdrant import QdrantError
from knowledge_assistant.search.books import Result
from knowledge_assistant.wiki.kiwix import KiwixError
from knowledge_assistant.wiki.search import WikiResult, WikiSearch, fingerprint

OVERLAP_CHARACTERS = 40  # the end of a passage, as this many characters of its plain text, is looked for in the next
MIN_OVERLAP_CHARACTERS = 30  # a passage shorter than this is never taken to overlap


class SearchFailed(Exception):
    """Neither the books nor Wikipedia could be searched; the message says why for each."""


@dataclass(frozen=True)
class Candidate:
    source: str  # "books" or "wiki"
    text: str
    document: str  # the book file or the article link: only passages of one document can overlap
    origin: Result | WikiResult  # what the first search found, with its own score and details


@dataclass(frozen=True)
class Ranked:
    candidate: Candidate
    score: float  # the reranker's, between 0 and 1


@dataclass
class Combined:
    results: list[Ranked] = field(default_factory=list)
    keywords: str = ""
    keywords_note: str = ""
    books_candidates: int = 0
    wiki_candidates: int = 0
    duplicates: int = 0  # candidates left out because another had the same text
    overlaps: int = 0  # ranked passages skipped because they repeat the end of a better one
    notes: list[str] = field(default_factory=list)  # what could not be used, in words
    wiki: WikiSearch | None = None  # the details of the Wikipedia search, None if it could not run
    seconds: dict[str, float] = field(default_factory=dict)


def _candidates(books: list[Result], wiki: list[WikiResult]) -> list[Candidate]:
    return [Candidate("books", r.hit.payload["text"], r.hit.payload["book"], r) for r in books] + [
        Candidate("wiki", r.passage.text, r.passage.url, r) for r in wiki
    ]


def _overlaps(first: str, second: str) -> bool:
    """Does one of the two start with the end of the other?"""
    a, b = fingerprint(first), fingerprint(second)
    if min(len(a), len(b)) < MIN_OVERLAP_CHARACTERS:
        return False
    return a[-OVERLAP_CHARACTERS:] in b or b[-OVERLAP_CHARACTERS:] in a


def search_all(
    question: str,
    *,
    top: int,
    find_books: Callable[[], list[Result]],
    find_keywords: Callable[[], tuple[str, str]],
    find_wiki: Callable[[str], WikiSearch],
    rerank: Callable[[str, list[str]], list[float]],
) -> Combined:
    """The `top` passages of the books and Wikipedia together, best first.

    `find_keywords` gives (the keywords, how they were made) and `find_wiki` takes the keywords.
    """
    question = question.strip()
    if not question:
        raise ValueError("the question is empty")
    outcome = Combined()
    begun = time.perf_counter()

    def timed_keywords() -> tuple[str, str, float]:
        started = time.perf_counter()
        words, note = find_keywords()
        return words, note, time.perf_counter() - started

    errors: list[str] = []
    with ThreadPoolExecutor(1) as pool:
        keywords = pool.submit(timed_keywords)

        started = time.perf_counter()
        books: list[Result] = []
        books_failed = False
        try:
            books = find_books()
        except QdrantError as error:
            books_failed = True
            errors.append(f"the books: {error}")
            outcome.notes.append(f"the books were not searched: {error}")
        outcome.seconds["books"] = time.perf_counter() - started

        outcome.keywords, outcome.keywords_note, outcome.seconds["keywords"] = keywords.result()

    started = time.perf_counter()
    wiki: list[WikiResult] = []
    wiki_failed = False
    try:
        outcome.wiki = find_wiki(outcome.keywords)
        wiki = outcome.wiki.results
        if not wiki:
            outcome.notes.append("Wikipedia had nothing: no article matched the keywords")
    except KiwixError as error:
        wiki_failed = True
        errors.append(f"Wikipedia: {error}")
        outcome.notes.append(f"Wikipedia was not searched: {error}")
    outcome.seconds["wiki"] = time.perf_counter() - started

    if books_failed and wiki_failed:
        raise SearchFailed("neither source could be searched:\n" + "\n".join(errors))

    outcome.books_candidates, outcome.wiki_candidates = len(books), len(wiki)
    seen: set[str] = set()
    candidates: list[Candidate] = []
    for candidate in _candidates(books, wiki):
        key = fingerprint(candidate.text)
        if key in seen:
            outcome.duplicates += 1
        else:
            seen.add(key)
            candidates.append(candidate)

    started = time.perf_counter()
    scores = rerank(question, [c.text for c in candidates]) if candidates else []
    outcome.seconds["rerank"] = time.perf_counter() - started

    chosen: list[Ranked] = []
    for ranked in sorted((Ranked(c, s) for c, s in zip(candidates, scores, strict=True)), key=lambda r: -r.score):
        if len(chosen) == top:
            break
        if any(
            kept.candidate.document == ranked.candidate.document
            and _overlaps(kept.candidate.text, ranked.candidate.text)
            for kept in chosen
        ):
            outcome.overlaps += 1
            continue
        chosen.append(ranked)
    outcome.results = chosen
    outcome.seconds["total"] = time.perf_counter() - begun
    return outcome
