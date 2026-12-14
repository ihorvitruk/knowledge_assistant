"""The passages given to the model, with what a citation under the answer needs."""

from dataclasses import dataclass

from knowledge_assistant.search.books import Result
from knowledge_assistant.search.combined import Ranked


@dataclass(frozen=True)
class Source:
    number: int  # the mark [number] in the answer, from 1, in the order of the ranking
    kind: str  # "books" or "wiki"
    title: str  # the book or the article
    author: str | None
    where: str  # "p. 12" or "section: ..." for a book; "Wikipedia > section" for an article
    link: str  # the file of a book; the link on the local Kiwix for an article
    text: str


def _page(kind: str, location: str) -> str:
    if kind == "page":
        return f"pp. {location}" if "-" in location else f"p. {location}"
    return f"section: {location}" if location else ""


def sources_from(ranked: list[Ranked]) -> list[Source]:
    sources: list[Source] = []
    for number, item in enumerate(ranked, start=1):
        candidate, origin = item.candidate, item.candidate.origin
        if candidate.source == "books":
            assert isinstance(origin, Result)
            payload = origin.hit.payload
            sources.append(
                Source(
                    number,
                    "books",
                    payload["title"],
                    payload.get("author"),
                    _page(payload["kind"], payload["location"]),
                    payload["book"],
                    candidate.text,
                )
            )
        else:
            passage = origin.passage
            where = " > ".join(part for part in (passage.zim, passage.section) if part)
            sources.append(Source(number, "wiki", passage.title, None, where, passage.url, candidate.text))
    return sources
