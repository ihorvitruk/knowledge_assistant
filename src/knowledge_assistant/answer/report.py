"""The lines printed under an answer: the sources it cites, and what was searched when it cites none."""

from knowledge_assistant.answer.sources import Source
from knowledge_assistant.search.combined import Combined

SNIPPET_CHARACTERS = 300


def _text(source: Source, full: bool) -> str:
    text = " ".join(source.text.split())
    if not full and len(text) > SNIPPET_CHARACTERS:
        text = text[: SNIPPET_CHARACTERS - 3] + "..."
    return text


def sources_lines(sources: list[Source], cited: list[int], full: bool) -> list[str]:
    """One entry for each cited source, by number: what it is, where to open it, and its passage."""
    by_number = {source.number: source for source in sources}
    lines: list[str] = []
    for number in sorted(set(cited)):
        source = by_number[number]
        parts = [f'"{source.title}"']
        if source.author:
            parts.append(source.author)
        if source.where:
            parts.append(source.where)
        lines.append(f"[{number}] {', '.join(parts)}")
        lines.append(f"    {'file' if source.kind == 'books' else 'link'}: {source.link}")
        lines.append(f"    {_text(source, full)}")
    return lines


def searched_lines(found: Combined, given: int) -> list[str]:
    """What the question was searched in, for an answer that cites nothing."""
    lines = [
        f"searched: {found.books_candidates} passages from the books and {found.wiki_candidates} from Wikipedia "
        f"(keywords: {found.keywords or 'none'}); {given} went to the model",
    ]
    lines.extend(f"note: {note}" for note in found.notes)
    return lines
