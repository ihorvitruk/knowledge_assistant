"""A catalog of titles and authors, written by hand, for books whose files do not say.

A citation names the book, so the title and the author must be right in every one of
the thousands of passages. A file's own metadata is often wrong or empty (a survival
manual whose PDF says its title is "Chapter 1", chapters of one guide that have no
title at all), and nothing can repair that automatically. So the catalog is a small
file that Ihor controls and that wins over the metadata.

library/catalog.toml has one entry for each book, or for each group of books, named by
its path inside the books folder, and the title and the author below it:

    ["atp-3-50-21-survival-2018.pdf"]
    title = "ATP 3-50.21 Survival"
    author = "Headquarters, Department of the Army"

    ["guide/*.pdf"]                  # a pattern: every PDF in the folder "guide"
    author = "The Agency"

Entries apply from the top down and a later entry overrides an earlier one, field by
field, so a general pattern goes first and a book's own entry after it. The file is
checked when it is read: a typo in a key, a title that is not text or a stray line
outside an entry is an error that names it, and an entry that matches no book is
reported by the `catalog` command. The file is personal, like config.toml, and is
not in Git; catalog.example.toml is.
"""

import dataclasses
import fnmatch
import tomllib
from collections.abc import Iterable
from dataclasses import dataclass
from pathlib import Path

from pydantic import BaseModel, ConfigDict, Field, ValidationError

from knowledge_assistant.books.auto import AutoStore, needs_author, needs_title
from knowledge_assistant.books.model import Book


class CatalogError(Exception):
    """The catalog file cannot be used; the message names the file and what is wrong."""


class _Entry(BaseModel):
    model_config = ConfigDict(extra="forbid")

    title: str | None = Field(None, min_length=1)
    author: str | None = Field(None, min_length=1)


@dataclass(frozen=True)
class Catalog:
    path: Path | None = None  # None when there is no catalog file
    entries: tuple[tuple[str, _Entry], ...] = ()
    auto: AutoStore | None = None  # what the program found out for itself; yours wins over it

    @property
    def exists(self) -> bool:
        return self.path is not None

    def apply(self, book: Book, root: Path) -> Book:
        """The book with the title and author that the entries give it, if any."""
        try:
            name = book.path.relative_to(root).as_posix()
        except ValueError:  # the book is not under the root; no entry can name it
            return book

        changes: dict[str, str] = {}
        for pattern, entry in self.entries:
            if fnmatch.fnmatchcase(name, pattern):
                if entry.title:
                    changes.update(title=entry.title, title_from="catalog")
                if entry.author:
                    changes.update(author=entry.author, author_from="catalog")
        book = dataclasses.replace(book, **changes) if changes else book
        return self._apply_auto(book, name)

    def _apply_auto(self, book: Book, name: str) -> Book:
        """Fill in what is still missing with what the program found out, if that is up to date."""
        entry = self.auto.get(name) if self.auto else None
        if entry is None or not self.auto.is_fresh(name, book.path):
            return book
        changes: dict[str, str] = {}
        title_replaced = bool(entry.title) and needs_title(book)
        if title_replaced:
            changes.update(title=entry.title, title_from="auto")
        # The author that came with a useless title is as doubtful as the title.
        if entry.author and book.author_from != "catalog" and (needs_author(book) or title_replaced):
            changes.update(author=entry.author, author_from="auto")
        return dataclasses.replace(book, **changes) if changes else book

    def unmatched(self, names: Iterable[str]) -> list[str]:
        """The patterns of the entries that match none of the book names."""
        names = list(names)
        return [
            pattern
            for pattern, _ in self.entries
            if not any(fnmatch.fnmatchcase(name, pattern) for name in names)
        ]


def load_catalog(path: Path, auto_path: Path | None = None) -> Catalog:
    """Read the catalog file. A missing file is an empty catalog; a bad one is a CatalogError.

    `auto_path` is the file where the program keeps the titles it found out for itself.
    """
    auto = AutoStore.load(auto_path) if auto_path else None
    if not path.is_file():
        return Catalog(None, (), auto)
    try:
        data = tomllib.loads(path.read_text(encoding="utf-8"))
    except tomllib.TOMLDecodeError as error:
        raise CatalogError(f"{path} is not valid TOML: {error}") from error

    entries = []
    for pattern, value in data.items():
        if not isinstance(value, dict):
            raise CatalogError(
                f"{path}: '{pattern}' is not inside an entry. Put the name of the book "
                f'in square brackets on a line of its own, for example ["book.pdf"], and the '
                "title and author under it"
            )
        try:
            entries.append((pattern, _Entry.model_validate(value)))
        except ValidationError as error:
            problems = "; ".join(
                f"{'.'.join(str(part) for part in problem['loc'])}: {problem['msg']}"
                for problem in error.errors()
            )
            raise CatalogError(f"{path}: entry '{pattern}': {problems} (allowed keys: title, author)") from error
    return Catalog(path, tuple(entries), auto)
