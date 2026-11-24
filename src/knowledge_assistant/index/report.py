"""The lines that `knowledge_assistant index` prints."""

from knowledge_assistant.index.sync import Item, Plan, Result


def _plural(count: int, word: str) -> str:
    return f"{count:,} {word}" if count == 1 else f"{count:,} {word}s"


def duration(seconds: float) -> str:
    if seconds < 60:
        return f"{seconds:.1f} s"
    minutes, rest = divmod(round(seconds), 60)
    return f"{minutes} min {rest} s"


def start_line(number: int, total: int, item: Item) -> str:
    return f"[{number}/{total}] {item.status:<8} {item.name} ..."


def done_line(number: int, total: int, item: Item, passages: int, seconds: float) -> str:
    return f"[{number}/{total}] {item.status:<8} {item.name}: {_plural(passages, 'passage')}, {duration(seconds)}"


def removed_line(name: str) -> str:
    return f"removed  {name} (no longer in the library)"


def summary_lines(
    plan: Plan, result: Result, skipped: int, in_index: int, seconds: float
) -> list[str]:
    new = sum(item.status == "new" for item in plan.todo)
    changed = len(plan.todo) - new
    parts = [
        f"{new} new",
        f"{changed} changed",
        f"{len(plan.unchanged)} unchanged",
        f"{len(plan.removed)} removed",
        f"{skipped} skipped",
    ]
    books = len(plan.todo) + len(plan.unchanged)
    lines = [f"{_plural(books, 'book')}: {', '.join(parts)}"]
    if plan.todo or plan.removed:
        lines.append(
            f"passages: {result.passages:,} written; the index now holds {_plural(in_index, 'passage')}"
        )
    else:
        lines.append(f"nothing changed: the index is up to date ({_plural(in_index, 'passage')})")
    lines.append(f"time: {duration(seconds)}")
    return lines
