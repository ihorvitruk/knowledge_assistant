"""What `ask` saves about an answer: the passages with their scores, the keywords, the counts, the times (story 4.2)."""

from knowledge_assistant.answer.sources import Source
from knowledge_assistant.chats.store import AnswerDetails
from knowledge_assistant.llm import Generation
from knowledge_assistant.search.combined import Combined


def _generation(generation: Generation) -> dict:
    return {
        "prompt_tokens": generation.prompt_tokens,
        "cached_prompt_tokens": generation.cached_prompt_tokens,
        "completion_tokens": generation.completion_tokens,
        "thinking_characters": generation.thinking_characters,
        "seconds_to_first_token": generation.seconds_to_first_token,
        "seconds_total": round(generation.seconds_total, 3),
    }


def answer_details(
    provider: str,
    model: str,
    found: Combined,
    sources: list[Source],
    cited: list[int],
    unknown: list[int],
    generation: Generation,
    trace_id: str | None = None,
) -> AnswerDetails:
    """The details of an answer made from a search: every passage given to the model, which of them were cited."""
    given = [
        {
            "number": source.number, "kind": source.kind, "title": source.title, "author": source.author,
            "where": source.where, "link": source.link, "text": source.text, "score": round(ranked.score, 4),
        }
        for source, ranked in zip(sources, found.results, strict=True)
    ]  # fmt: skip
    return AnswerDetails(
        model=model,
        keywords=found.keywords,
        trace_id=trace_id,
        cited=list(cited),
        sources=given,
        details={
            "provider": provider,
            "keywords_note": found.keywords_note,
            "books_candidates": found.books_candidates,
            "wiki_candidates": found.wiki_candidates,
            "duplicates": found.duplicates,
            "overlaps": found.overlaps,
            "notes": list(found.notes),
            "search_seconds": {name: round(value, 3) for name, value in found.seconds.items()},
            "unknown_citations": list(unknown),
            "generation": _generation(generation),
        },
    )


def answer_details_without_search(provider: str, model: str, generation: Generation, trace_id: str | None = None) -> AnswerDetails:
    """The details of an answer from the model alone: no passages, only the model and its numbers."""
    return AnswerDetails(model=model, trace_id=trace_id, details={"provider": provider, "no_search": True, "generation": _generation(generation)})
