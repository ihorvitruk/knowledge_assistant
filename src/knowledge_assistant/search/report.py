"""The lines that `knowledge_assistant search books` prints."""

from knowledge_assistant.passages.report import citation_text
from knowledge_assistant.search.books import Result

SNIPPET_CHARACTERS = 300


def _rank(label: str, rank: int | None) -> str:
    return f"{label} #{rank}" if rank else f"{label} -"


def header(question: str, mode: str, top: int, candidates: int, rrf_k: int) -> list[str]:
    how = {
        "hybrid": f"hybrid: {candidates} candidates from each search by meaning and by words, fused by rank (k={rrf_k})",
        "dense": "by meaning only",
        "sparse": "by words only",
    }[mode]
    return [f'question: "{question}"', f"search: {how}; top {top}"]


def result_lines(number: int, result: Result, mode: str, full: bool) -> list[str]:
    payload = result.hit.payload
    ranks = []
    if mode in ("hybrid", "dense"):
        ranks.append(_rank("meaning", result.dense_rank))
    if mode in ("hybrid", "sparse"):
        ranks.append(_rank("words", result.sparse_rank))
    cite = citation_text(
        payload["title"], payload.get("author"), payload["kind"], payload["location"], payload["book"]
    )
    text = " ".join(payload["text"].split())
    if not full and len(text) > SNIPPET_CHARACTERS:
        text = text[: SNIPPET_CHARACTERS - 3] + "..."
    return ["", f"{number}. score {result.hit.score:.4f}   {'   '.join(ranks)}", f"   {cite}", f"   {text}"]


def timing_lines(model_seconds: float, embed_seconds: float, search_seconds: float, passages: int) -> list[str]:
    return [
        "",
        f"model loaded in {model_seconds:.1f} s; embedding the question {embed_seconds * 1000:.0f} ms; "
        f"searching {passages:,} passages {search_seconds * 1000:.0f} ms",
    ]
