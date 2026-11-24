"""Keeping the index in step with the library (ADR 0004).

Every passage is stored with the *key* of the book it came from: a hash of the file, the title and
author it is cited with, how it was cut, and which model embedded it. A run reads the keys of what is
stored and compares them with the keys of the books on disk, so it only does the work that changed.
Nothing is stored about "what happened last time": the index itself is the record.

Safe to stop at any time: the new passages are written first and the old ones of the book are deleted
only after the last new one is in, and a book whose passages are not all there is done again.
"""

import hashlib
import json
import time
import uuid
from collections.abc import Callable, Sequence
from dataclasses import dataclass, field
from pathlib import Path

from knowledge_assistant.books.model import Book
from knowledge_assistant.config import Settings
from knowledge_assistant.index.qdrant import Point, Qdrant
from knowledge_assistant.passages import Passage, TokenCounter, make_passages

# Change this number when the code starts to make different passages or points from the same input:
# every book is then indexed again.
FORMAT = 1
_NAMESPACE = uuid.UUID("6f1b3d4e-6a43-4c0e-9d52-3d1a7e6f0b21")


def passage_id(book: str, index: int) -> str:
    """The same book and passage number always give the same id, so a second write replaces the first."""
    return str(uuid.uuid5(_NAMESPACE, f"{book}\n{index}"))


def file_hash(path: Path) -> str:
    digest = hashlib.sha256()
    with path.open("rb") as handle:
        for block in iter(lambda: handle.read(1 << 20), b""):
            digest.update(block)
    return digest.hexdigest()


def book_key(book: Book, settings: Settings) -> str:
    """Everything that decides what the book's passages look like. Same key, same passages."""
    parts = {
        "format": FORMAT,
        "file": file_hash(book.path),
        "title": book.title,
        "author": book.author,
        "passages": settings.passages.model_dump(),
        "model": settings.models.embedding,
        "max_length": settings.models.max_length,
    }
    return hashlib.sha256(json.dumps(parts, sort_keys=True).encode()).hexdigest()[:16]


@dataclass(frozen=True)
class Item:
    name: str  # the path under the books folder, with /
    book: Book
    key: str
    status: str  # "new" (not in the index) or "changed" (in the index, but not as it is now)


@dataclass
class Plan:
    todo: list[Item] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    removed: list[str] = field(default_factory=list)  # in the index, no longer in the library


@dataclass
class Result:
    passages: int = 0
    removed: list[str] = field(default_factory=list)


def make_plan(
    books: Sequence[Book], root: Path, state: dict[str, dict[str, tuple[int, int]]], settings: Settings
) -> Plan:
    """Compare the books on disk with what the index holds."""
    plan = Plan()
    names = set()
    for book in sorted(books, key=lambda b: b.path):
        name = book.path.relative_to(root).as_posix()
        names.add(name)
        key = book_key(book, settings)
        stored = state.get(name)
        if stored is None:
            plan.todo.append(Item(name, book, key, "new"))
        elif set(stored) == {key} and stored[key][0] == stored[key][1]:
            plan.unchanged.append(name)  # only this key, and all of its passages are there
        else:
            plan.todo.append(Item(name, book, key, "changed"))
    plan.removed = sorted(set(state) - names)
    return plan


def _payload(item: Item, passage: Passage, total: int, model: str) -> dict:
    return {
        "book": item.name,
        "key": item.key,
        "total": total,
        "index": passage.index,
        "title": passage.title,
        "author": passage.author,
        "kind": passage.kind,
        "location": passage.location,
        "text": passage.text,
        "tokens": passage.tokens,
        "model": model,
    }


def apply(
    plan: Plan,
    root: Path,
    qdrant: Qdrant,
    embed: Callable[[list[str]], list],
    count_tokens: TokenCounter,
    settings: Settings,
    *,
    group_size: int = 64,
    on_start: Callable[[int, int, Item], None] | None = None,
    on_book: Callable[[int, int, Item, int, float], None] | None = None,
) -> Result:
    """Do what the plan says: remove the gone books, then index each new or changed book."""
    result = Result()
    for name in plan.removed:
        qdrant.delete_book(name)
        result.removed.append(name)

    collection_ready = False
    for number, item in enumerate(plan.todo, start=1):
        started = time.perf_counter()
        if on_start:
            on_start(number, len(plan.todo), item)
        passages = make_passages(item.book, count_tokens, settings.passages)
        for start in range(0, len(passages), group_size):
            group = passages[start : start + group_size]
            embeddings = embed([passage.text for passage in group])
            if not collection_ready:
                qdrant.ensure_collection(len(embeddings[0].dense))
                collection_ready = True
            qdrant.upsert(
                [
                    Point(
                        passage_id(item.name, passage.index),
                        [float(x) for x in embedding.dense],
                        dict(embedding.sparse),
                        _payload(item, passage, len(passages), settings.models.embedding),
                    )
                    for passage, embedding in zip(group, embeddings, strict=True)
                ]
            )
        qdrant.delete_book(item.name, except_key=item.key)  # only now are the old passages not needed
        result.passages += len(passages)
        if on_book:
            on_book(number, len(plan.todo), item, len(passages), time.perf_counter() - started)
    return result
