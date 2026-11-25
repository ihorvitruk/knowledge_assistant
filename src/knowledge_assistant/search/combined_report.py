"""The lines that `knowledge_assistant search "question"` prints (books and Wikipedia, reranked)."""

from knowledge_assistant.passages.report import citation_text
from knowledge_assistant.search.books import Result
from knowledge_assistant.search.combined import Combined, Ranked

SNIPPET_CHARACTERS = 300
LIMIT_SECONDS = 15  # the brief: search within 15 s


def header(question: str, found: Combined, reranker: str, top: int) -> list[str]:
    lines = [f'question: "{question}"', f'keywords for Wikipedia: "{found.keywords}"  ({found.keywords_note})']
    wiki = f"{found.wiki_candidates} from Wikipedia"
    if found.wiki is not None:
        wiki += (
            f" ({found.wiki.articles} articles of {found.wiki.zims_searched} ZIM files, "
            f"{found.wiki.passages} passages embedded)"
        )
    lines.append(f"candidates: {found.books_candidates} from the books, {wiki}")
    lines.append(f"ranked together by {reranker}; top {top}")
    return lines


def ranked_lines(number: int, ranked: Ranked, full: bool) -> list[str]:
    candidate = ranked.candidate
    origin = candidate.origin
    if candidate.source == "books":
        assert isinstance(origin, Result)
        payload = origin.hit.payload
        what = citation_text(
            payload["title"], payload.get("author"), payload["kind"], payload["location"], payload["book"]
        )
        first = f"first search: meaning #{origin.dense_rank or '-'}, words #{origin.sparse_rank or '-'}"
        place = [f"   {what}"]
    else:
        passage = origin.passage
        where = " > ".join(part for part in (passage.title, passage.section) if part)
        first = f"first search: meaning score {origin.score:.3f}"
        place = [f"   {passage.zim}: {where}", f"   {passage.url}"]
    text = " ".join(candidate.text.split())
    if not full and len(text) > SNIPPET_CHARACTERS:
        text = text[: SNIPPET_CHARACTERS - 3] + "..."
    return ["", f"{number}. rerank {ranked.score:.4f}   [{candidate.source}]   ({first})", *place, f"   {text}"]


def footer(found: Combined, model_seconds: float) -> list[str]:
    lines = [""]
    if found.duplicates or found.overlaps or (found.wiki and (found.wiki.duplicates or found.wiki.capped)):
        wiki = found.wiki
        lines.append(
            "left out: "
            f"{found.duplicates + (wiki.duplicates if wiki else 0)} duplicate passages, "
            f"{found.overlaps} passages that repeat the end of a better one, "
            f"{wiki.capped if wiki else 0} Wikipedia passages not embedded (the caps per article and in all)"
        )
    for note in found.notes:
        lines.append(f"note: {note}")
    if found.wiki is not None:
        for name, why in found.wiki.skipped:
            lines.append(f"not used: {name}: {why}")
    s = found.seconds
    lines.append(
        f"seconds: keywords {s['keywords']:.1f} (while the books were searched, {s['books']:.1f}); "
        f"Wikipedia {s['wiki']:.1f}; rerank {s['rerank']:.1f}; total {s['total']:.1f} "
        f"({'within' if s['total'] <= LIMIT_SECONDS else 'OVER'} the {LIMIT_SECONDS} s limit); "
        f"models loaded in {model_seconds:.1f} s"
    )
    return lines
