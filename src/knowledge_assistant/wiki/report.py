"""The lines that `knowledge_assistant zims` and `knowledge_assistant search wiki` print."""

from pathlib import Path

from knowledge_assistant.wiki.kiwix import Zim
from knowledge_assistant.wiki.search import WikiResult, WikiSearch

SNIPPET_CHARACTERS = 300


def size_text(bytes_: int | None) -> str:
    if bytes_ is None:
        return "?"
    value = float(bytes_)
    for unit in ("B", "KB", "MB", "GB"):
        if value < 1000 or unit == "GB":
            return f"{value:.0f} {unit}" if unit in ("B", "KB") else f"{value:.1f} {unit}"
        value /= 1000
    return f"{value:.1f} GB"


def status(zim: Zim, disabled: list[str]) -> str:
    if any(zim.matches(off) for off in disabled):
        return "turned off"
    if not zim.fulltext:
        return "skipped: no full-text index"
    return "searched"


def zim_lines(zims: list[Zim], zim_dir: Path, disabled: list[str]) -> list[str]:
    """A table of the ZIM files in use, and a summary under it."""
    rows = []
    for zim in zims:
        file = zim_dir / f"{zim.id}.zim"
        size = file.stat().st_size if file.is_file() else None
        rows.append((zim, size, status(zim, disabled)))
    width = max([len(z.title) for z in zims] + [5])
    lines = [f"{'title':<{width}}  {'lang':<5}{'articles':>12}{'size':>10}  {'full-text':<10}status"]
    for zim, size, state in rows:
        lines.append(
            f"{zim.title:<{width}}  {zim.language:<5}{zim.articles:>12,}{size_text(size):>10}  "
            f"{'yes' if zim.fulltext else 'no':<10}{state}"
        )
    total = sum(size or 0 for _, size, _ in rows)
    counts = {key: sum(state == key for *_, state in rows) for key in ("searched", "turned off")}
    without = sum(not zim.fulltext for zim in zims)
    lines += [
        "",
        f"{len(zims)} ZIM files, {size_text(total)}: {counts['searched']} searched, "
        f"{without} without a full-text index, {counts['turned off']} turned off",
    ]
    served = {f"{zim.id}.zim" for zim in zims}
    unserved = sorted(p.name for p in zim_dir.glob("*.zim") if p.name not in served) if zim_dir.is_dir() else []
    if unserved:
        lines.append(f"on disk but not served by kiwix-serve (restart it: docker compose restart kiwix): {', '.join(unserved)}")
    return lines


def header(question: str, keywords: str, found: WikiSearch, articles_per_zim: int) -> list[str]:
    lines = [f'question: "{question}"']
    if keywords != question:
        lines.append(f'keywords: "{keywords}"')
    lines.append(
        f"searched {found.zims_searched} ZIM files (top {articles_per_zim} articles each): "
        f"{found.articles} articles read, {found.passages:,} passages scored by meaning"
    )
    return lines


def result_lines(number: int, result: WikiResult, full: bool) -> list[str]:
    passage = result.passage
    where = " > ".join(part for part in (passage.title, passage.section) if part)
    text = " ".join(passage.text.split())
    if not full and len(text) > SNIPPET_CHARACTERS:
        text = text[: SNIPPET_CHARACTERS - 3] + "..."
    return [
        "",
        f"{number}. score {result.score:.4f}   {passage.zim}: {where}",
        f"   {passage.url}",
        f"   {text}",
    ]


def skipped_lines(found: WikiSearch) -> list[str]:
    if not found.skipped:
        return []
    return ["", "not used:"] + [f"  {name}: {why}" for name, why in found.skipped]


def timing_line(kiwix_seconds: float, embed_seconds: float) -> str:
    return f"kiwix-serve (search and read) {kiwix_seconds:.1f} s; embedding {embed_seconds:.1f} s"
