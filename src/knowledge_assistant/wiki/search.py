"""Search Wikipedia and the other ZIM files for a question (ADR 0006).

1. The keywords go to the full-text search of every ZIM that is turned on and has an index.
2. The top articles of each are fetched and cut into passages.
3. The same text found in two ZIM files (Wikipedia and MDWiki share many articles) is kept once, even when the
   two copies are cut into passages differently. Embedding is the main cost, so each article gives at most
   `passages_per_article` passages (those that share most words with the keywords first) and all together at most
   `max_embedded`, the articles taking turns.
4. The passages are scored against the *question* with the meaning vector of bge-m3, and the best are kept.

The searches and the fetches wait on kiwix-serve, so they run at the same time. The embedding runs after.
"""

from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass, field

import re

import numpy as np

from knowledge_assistant.config import Settings
from knowledge_assistant.passages import TokenCounter
from knowledge_assistant.wiki.articles import WikiPassage, article_passages
from knowledge_assistant.wiki.kiwix import Hit, Kiwix, KiwixError, Zim

WORKERS = 8
SHINGLE = 6  # words in a run, to tell that two passages are copies of one text
COPY_SHARE = 0.6  # a passage is a copy when this share of its runs of words was already in a passage that was kept


@dataclass(frozen=True)
class WikiResult:
    passage: WikiPassage
    score: float  # the cosine similarity of the passage to the question


@dataclass
class WikiSearch:
    results: list[WikiResult] = field(default_factory=list)
    skipped: list[tuple[str, str]] = field(default_factory=list)  # (ZIM or article, why it was not used)
    zims_searched: int = 0
    articles: int = 0
    passages: int = 0  # how many were scored
    duplicates: int = 0  # passages left out because another ZIM file had the same text
    capped: int = 0  # passages left out because their article gave more than `passages_per_article`


def _cosine(question: np.ndarray, passages: np.ndarray) -> np.ndarray:
    norms = np.linalg.norm(passages, axis=1) * np.linalg.norm(question)
    return (passages @ question) / np.where(norms == 0, 1, norms)


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.casefold())


def fingerprint(text: str) -> str:
    """The text without case, punctuation and spacing: two copies of one passage have the same one."""
    return " ".join(_words(text))


def _shingles(text: str) -> set[tuple[str, ...]]:
    """Every run of SHINGLE words of the text: two copies of a passage share nearly all of them, even when cut differently."""
    words = _words(text)
    return {tuple(words[i : i + SHINGLE]) for i in range(max(len(words) - SHINGLE + 1, 1))}


def _prioritise(passages: list[WikiPassage], keywords: str) -> list[WikiPassage]:
    """The passages of one article, those that share most words with the keywords first, then in article order."""
    wanted = set(_words(keywords))

    def matches(passage: WikiPassage) -> int:
        return len(wanted & set(_words(f"{passage.section} {passage.text}")))

    return sorted(passages, key=lambda passage: (-matches(passage), passage.index))


def _within_budget(lists: list[list[WikiPassage]], budget: int) -> list[WikiPassage]:
    """At most `budget` passages, taking turns: the first of every article, then the second of every article, ..."""
    taken: list[WikiPassage] = []
    for place in range(max((len(items) for items in lists), default=0)):
        for items in lists:
            if place < len(items) and len(taken) < budget:
                taken.append(items[place])
    return taken


def search_wiki(
    kiwix: Kiwix,
    zims: list[Zim],
    question: str,
    keywords: str,
    embed: Callable[[list[str]], list],
    count_tokens: TokenCounter,
    settings: Settings,
) -> WikiSearch:
    config = settings.wiki
    outcome = WikiSearch()

    searched: list[Zim] = []
    for zim in zims:
        if any(zim.matches(off) for off in config.disabled):
            outcome.skipped.append((zim.title, "turned off in the settings"))
        elif not zim.fulltext:
            outcome.skipped.append((zim.title, "has no full-text index"))
        else:
            searched.append(zim)
    outcome.zims_searched = len(searched)

    def find(zim: Zim) -> tuple[Zim, list[Hit] | KiwixError]:
        try:
            return zim, kiwix.search(zim.id, keywords, limit=config.articles_per_zim).hits
        except KiwixError as error:
            return zim, error

    with ThreadPoolExecutor(WORKERS) as pool:
        found = list(pool.map(find, searched))

    wanted: list[tuple[Zim, Hit]] = []
    for zim, hits in found:
        if isinstance(hits, KiwixError):
            outcome.skipped.append((zim.title, str(hits)))
        else:
            wanted.extend((zim, hit) for hit in hits)

    def fetch(item: tuple[Zim, Hit]) -> tuple[Zim, Hit, str | KiwixError]:
        zim, hit = item
        try:
            return zim, hit, kiwix.fetch(hit.link)
        except KiwixError as error:
            return zim, hit, error

    with ThreadPoolExecutor(WORKERS) as pool:
        pages = list(pool.map(fetch, wanted))

    per_article: list[list[WikiPassage]] = []
    seen: set[tuple[str, ...]] = set()
    for zim, hit, html in pages:
        if isinstance(html, KiwixError):
            outcome.skipped.append((zim.title, f"article {hit.title}: {html}"))
            continue
        outcome.articles += 1
        found_here = article_passages(
            zim=zim.title,
            title=hit.title,
            url=f"{kiwix.base_url}{hit.link}",
            html=html,
            count_tokens=count_tokens,
            settings=settings.passages,
        )
        fresh = []
        for passage in found_here:
            runs = _shingles(passage.text)
            if len(runs & seen) >= COPY_SHARE * len(runs):
                outcome.duplicates += 1
            else:
                seen |= runs
                fresh.append(passage)
        kept = _prioritise(fresh, keywords)[: config.passages_per_article]
        outcome.capped += len(fresh) - len(kept)
        per_article.append(kept)
    passages = _within_budget(per_article, config.max_embedded)
    outcome.capped += sum(len(items) for items in per_article) - len(passages)
    outcome.passages = len(passages)
    if not passages:
        return outcome

    asked = np.array([float(x) for x in embed([question.strip()])[0].dense])
    vectors = np.array([[float(x) for x in e.dense] for e in embed([p.text for p in passages])])
    scores = _cosine(asked, vectors)
    ranked = sorted(zip(passages, scores, strict=True), key=lambda pair: -pair[1])[: config.passages]
    outcome.results = [WikiResult(passage, float(score)) for passage, score in ranked]
    return outcome
