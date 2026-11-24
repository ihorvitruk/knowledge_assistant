"""Titles and authors that the program found out for itself, and what it remembers of them.

The program asks the local model to read the first pages of a book that has no usable
title or author, checks that what it answers is really printed there (see titles.py),
and keeps the result in a JSON file: library/catalog.auto.json. The file is a cache, not
something to edit: delete it and the program asks again. A title you write in the
catalog always wins over it.

An entry says which version of the file it was made for (its size and modification time),
so a book that is replaced by another file is asked about again.
"""

import json
import re
from dataclasses import asdict, dataclass
from pathlib import Path

from knowledge_assistant.books.model import Book

FORMAT_VERSION = 1

# A title that says nothing: empty, a heading word with a number, an office program's default,
# a file name, or just digits. A title from the file's metadata that looks like this is not used.
_GENERIC = re.compile(
    r"(?i)(chapter|section|part|page|document|untitled|title|slide)\s*[\d.:\-\s]*"
)
_LOOKS_LIKE_A_FILE = re.compile(r"(?i).*\.(pdf|docx?|epub|txt|indd|tmp|rtf)")


def is_weak_title(title: str, path: Path) -> bool:
    """Is this title no use in a citation?"""
    cleaned = title.strip()
    if len(cleaned) < 3 or cleaned.casefold() == path.stem.casefold():
        return True
    if re.fullmatch(r"[\d\s.\-_:]+", cleaned):
        return True
    if _GENERIC.fullmatch(cleaned) or _LOOKS_LIKE_A_FILE.fullmatch(cleaned):
        return True
    return "microsoft word" in cleaned.casefold()


def needs_title(book: Book) -> bool:
    """Does the book still need a title: the file's own title is the file name or a weak one?"""
    if book.title_from in ("catalog", "auto"):
        return False
    return book.title_from == "file name" or is_weak_title(book.title, book.path)


def needs_author(book: Book) -> bool:
    return book.author_from == "none"


@dataclass(frozen=True)
class AutoEntry:
    size: int  # of the file the answer was made for
    mtime_ns: int
    title: str | None  # None when the pages do not print one
    author: str | None
    model: str
    asked: str  # the date


class AutoStore:
    """The remembered answers, by path inside the books folder."""

    def __init__(self, path: Path | None, entries: dict[str, AutoEntry] | None = None) -> None:
        self.path = path
        self._entries = dict(entries or {})

    @classmethod
    def load(cls, path: Path) -> "AutoStore":
        """Read the cache. A missing or damaged file is an empty cache: it is rebuilt by asking again."""
        entries: dict[str, AutoEntry] = {}
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("version") == FORMAT_VERSION:
                for name, fields in data["books"].items():
                    entries[name] = AutoEntry(**fields)
        except (OSError, ValueError, KeyError, TypeError, AttributeError):
            entries = {}
        return cls(path, entries)

    def get(self, name: str) -> AutoEntry | None:
        return self._entries.get(name)

    def put(self, name: str, entry: AutoEntry) -> None:
        self._entries[name] = entry

    def is_fresh(self, name: str, file: Path) -> bool:
        """Was the entry made for this very file, as it is now?"""
        entry = self._entries.get(name)
        if entry is None:
            return False
        try:
            stat = file.stat()
        except OSError:
            return False
        return (entry.size, entry.mtime_ns) == (stat.st_size, stat.st_mtime_ns)

    def save(self) -> None:
        if self.path is None:
            return
        self.path.parent.mkdir(parents=True, exist_ok=True)
        data = {"version": FORMAT_VERSION, "books": {n: asdict(e) for n, e in sorted(self._entries.items())}}
        self.path.write_text(json.dumps(data, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
