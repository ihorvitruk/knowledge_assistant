"""Find a book's title and author without a person, and without trusting a model.

The local model is asked to READ the first pages of a book and copy the title and the
author as they are printed. It is told not to use what it remembers, because a title
from memory is a guess, and a wrong title looks like a fact in every citation.

Then the program checks the answer itself. A claim is kept only if it is really in
the text it was given: the first pages of the book, the name of the file and the folders
it lies in. A title the model made up, or rewrote, or put together from two places, is
refused, and the run says so. The check does not catch a mistake that is in the text
(a scan whose OCR read "Lofty" as "LORY" prints it that way), and it cannot find what
is not printed: a chapter file without a title page keeps its file name. A title you
write in the catalog beats the automatic one, for those cases.
"""

import re
from collections.abc import Callable
from dataclasses import dataclass
from datetime import date
from pathlib import Path

from knowledge_assistant.books.auto import (
    AutoEntry,
    AutoStore,
    is_weak_title,
    needs_author,
    needs_title,
)
from knowledge_assistant.books.catalog import Catalog
from knowledge_assistant.books.model import Book

__all__ = [
    "FillResult",
    "Suggestion",
    "fill",
    "front_matter",
    "is_printed",
    "is_weak_title",
    "normalise",
    "pending",
    "suggest",
]

PAGES = 3
MAX_CHARACTERS = 3000  # about 800 tokens: enough for a title page, quick to read

# The question that is asked of a book, and the model's instructions.
SYSTEM = (
    "You read the first pages of a book and report its title and its author exactly as they are "
    "printed there. Copy the words; do not translate, shorten, complete or correct them. "
    "For the author give only the names of the people or the organisation, separated by commas, "
    "and leave out their institutions and addresses. If the pages do not print the title, or do "
    "not print the author, use null for it. Never use what you remember about the book: only "
    "what is in the pages you are given. The folder and the file name are given too. If the pages "
    "do not print a title, but the folder name clearly names the whole book, give that name, "
    "written as a normal title with spaces and capital letters. If the pages and the file name "
    "spell a person's name differently, use the spelling that is clearer in the file name. "
    "Answer with one JSON object and nothing else: "
    '{"title": "...", "author": "..."}'
)

Chat = Callable[[str, str], dict]  # (instructions, the pages) -> the model's JSON answer


@dataclass(frozen=True)
class Suggestion:
    title: str | None  # None when nothing verified was found
    author: str | None
    rejected: tuple[str, ...] = ()  # what the model said that is not printed in the book


@dataclass(frozen=True)
class FillResult:
    name: str
    title: str | None
    author: str | None
    rejected: tuple[str, ...]


def normalise(text: str) -> str:
    """Text as compared: no case, no apostrophes, punctuation as spaces, no leading article."""
    text = text.casefold()
    text = re.sub(r"['`‘’]", "", text)  # "Captain's" and "Captains" are the same word
    text = " ".join(re.sub(r"[\W_]+", " ", text).split())
    return re.sub(r"^(the|a|an) ", "", text)


def _contains(evidence: str, claim: str) -> bool:
    return bool(claim) and f" {claim} " in f" {evidence} "


def is_printed(claim: str | None, evidence: str, *, names: bool = False) -> bool:
    """Is the claim in the evidence, word for word?

    A title must be there as a whole phrase. A list of names is there when each name is,
    wherever it is, since the names of authors are often printed in separate lines.
    """
    if not isinstance(claim, str) or not claim.strip():
        return False
    haystack = normalise(evidence)
    if not names:
        return _contains(haystack, normalise(claim))
    parts = [normalise(part) for part in re.split(r",|;|&|\band\b", claim)]
    parts = [part for part in parts if part]
    return bool(parts) and all(_contains(haystack, part) for part in parts)


def front_matter(book: Book, max_characters: int = MAX_CHARACTERS) -> str:
    """The text of the first pages of the book, cut to a length."""
    return "\n\n".join(unit.text for unit in book.units[:PAGES])[:max_characters]


def _looks_like_a_file_name(text: str) -> bool:
    """"ship-captains-medical-guide-22nd-edition": no spaces, no capitals, words joined by - or _."""
    return not re.search(r"\s", text) and text == text.lower() and len(re.findall(r"[-_]", text)) >= 2


def _text(value: object) -> str | None:
    return value.strip() or None if isinstance(value, str) else None


def suggest(book: Book, name: str, chat: Chat, model: str) -> Suggestion:
    """Ask the model for the title and author of the book, and keep only what is printed in it."""
    front = front_matter(book)
    folder, _, file_name = name.rpartition("/")
    where = (f"Folder: {folder}\n" if folder else "") + f"File name: {file_name}"
    answer = chat(SYSTEM, f"{where}\n\nFirst pages of the book:\n\n{front}")
    evidence = f"{front}\n{name}"  # the file name and its folders are evidence too

    title, author = _text(answer.get("title")), _text(answer.get("author"))
    rejected = []
    if title and _looks_like_a_file_name(title):
        rejected.append(f"title: {title} (it is a file name, not a title)")
        title = None
    elif title and not is_printed(title, evidence):
        rejected.append(f"title: {title}")
        title = None
    if author and not is_printed(author, evidence, names=True):
        rejected.append(f"author: {author}")
        author = None
    return Suggestion(title, author, tuple(rejected))


def _name(book: Book, root: Path) -> str:
    return book.path.relative_to(root).as_posix()


def pending(books: list[Book], root: Path, catalog: Catalog) -> list[Book]:
    """The books that lack a usable title or author and have not been asked about yet."""
    store = catalog.auto or AutoStore(None)
    return [
        book
        for book in books
        if (needs_title(book) or needs_author(book)) and not store.is_fresh(_name(book, root), book.path)
    ]


def fill(
    books: list[Book],
    root: Path,
    catalog: Catalog,
    chat: Chat,
    model: str,
    *,
    today: str | None = None,
    on_result: Callable[[int, int, FillResult], None] | None = None,
) -> list[FillResult]:
    """Ask about every book that needs it, and keep the answers.

    The answers are saved after each book, so a run that is stopped keeps what it has done.
    """
    store = catalog.auto or AutoStore(None)
    todo = pending(books, root, catalog)
    results = []
    for number, book in enumerate(todo, start=1):
        name = _name(book, root)
        suggestion = suggest(book, name, chat, model)
        stat = book.path.stat()
        store.put(
            name,
            AutoEntry(stat.st_size, stat.st_mtime_ns, suggestion.title, suggestion.author, model,
                      today or date.today().isoformat()),
        )  # fmt: skip
        store.save()
        result = FillResult(name, suggestion.title, suggestion.author, suggestion.rejected)
        results.append(result)
        if on_result:
            on_result(number, len(todo), result)
    return results
