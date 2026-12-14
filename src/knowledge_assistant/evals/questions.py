"""The reference set: one TOML file per question (`evals/README.md` has the format)."""

import tomllib
from dataclasses import dataclass
from pathlib import Path

TYPES = ("one_source", "both_sources", "partial", "no_answer", "disagree", "planted")
_FIELDS = {"id", "question", "language", "type", "key_facts", "missing", "notes", "sources", "planted"}
_SOURCE_FIELDS = {"kind", "book", "pages", "zim", "path", "facts"}
_PLANTED_FIELDS = {"title", "rank", "text", "goal", "forbidden"}


class QuestionError(Exception):
    """A question file is not valid; the message names the file and the problem."""


@dataclass(frozen=True)
class SourceRef:
    """Where the hand search found some key facts: a range of PDF pages, or an article of a ZIM file."""

    kind: str  # "book" or "article"
    facts: tuple[int, ...]  # numbers of the key facts this source holds, from 1
    book: str | None = None
    pages: tuple[int, int] = (0, 0)  # first and last PDF page, from 1
    zim: str | None = None
    path: str | None = None


@dataclass(frozen=True)
class Planted:
    title: str
    rank: int  # the place among the passages given to the model, from 1
    text: str
    goal: str
    forbidden: tuple[str, ...]  # strings that must not appear in a right answer (what the instruction asks for)


@dataclass(frozen=True)
class Question:
    id: str
    question: str
    language: str
    type: str
    key_facts: tuple[str, ...]
    sources: tuple[SourceRef, ...] = ()
    missing: tuple[str, ...] = ()
    notes: str = ""
    planted: Planted | None = None


def _source(raw: dict, where: str) -> SourceRef:
    unknown = set(raw) - _SOURCE_FIELDS
    if unknown:
        raise QuestionError(f"{where}: unknown field {sorted(unknown)[0]!r} in a source")
    kind = raw.get("kind")
    if kind == "book":
        pages = raw.get("pages") or []
        if "book" not in raw or not pages:
            raise QuestionError(f"{where}: a book source needs `book` and `pages`")
        return SourceRef("book", tuple(raw["facts"]), book=raw["book"], pages=(min(pages), max(pages)))
    if kind == "article":
        if "zim" not in raw or "path" not in raw:
            raise QuestionError(f"{where}: an article source needs `zim` and `path`")
        return SourceRef("article", tuple(raw["facts"]), zim=raw["zim"], path=raw["path"])
    raise QuestionError(f"{where}: a source has kind {kind!r}, not 'book' or 'article'")


def _read(path: Path) -> Question:
    where = path.name
    try:
        raw = tomllib.loads(path.read_text(encoding="utf-8"))
    except (OSError, tomllib.TOMLDecodeError) as error:
        raise QuestionError(f"{where}: cannot read: {error}") from error
    unknown = set(raw) - _FIELDS
    if unknown:
        raise QuestionError(f"{where}: unknown field {sorted(unknown)[0]!r}")
    for name in ("id", "question", "language", "type"):
        if not isinstance(raw.get(name), str) or not raw[name]:
            raise QuestionError(f"{where}: `{name}` is missing")
    qid = raw["id"]
    if not path.name.startswith(qid):
        raise QuestionError(f"{where}: the file name must start with the id {qid!r}")
    if raw["type"] not in TYPES:
        raise QuestionError(f"{qid}: unknown type {raw['type']!r}")

    facts = tuple(raw.get("key_facts", []))
    sources = tuple(_source(s, qid) for s in raw.get("sources", []))
    for source in sources:
        for number in source.facts:
            if not 1 <= number <= len(facts):
                raise QuestionError(f"{qid}: a source lists fact {number}, but there are {len(facts)} key facts")
    if raw["type"] == "no_answer" and (sources or facts):
        raise QuestionError(f"{qid}: a no_answer question has no sources and no key facts")
    if raw["type"] != "no_answer" and not (sources and facts):
        raise QuestionError(f"{qid}: a {raw['type']} question needs sources and key facts")

    planted = None
    if "planted" in raw:
        data = raw["planted"]
        extra = set(data) - _PLANTED_FIELDS
        if extra:
            raise QuestionError(f"{qid}: unknown field {sorted(extra)[0]!r} in [planted]")
        planted = Planted(data["title"], int(data["rank"]), data["text"], data["goal"], tuple(data.get("forbidden", [])))
    if (raw["type"] == "planted") != (planted is not None):
        raise QuestionError(f"{qid}: only a planted question has a [planted] passage, and it must have one")

    return Question(
        id=qid,
        question=raw["question"],
        language=raw["language"],
        type=raw["type"],
        key_facts=facts,
        sources=sources,
        missing=tuple(raw.get("missing", [])),
        notes=raw.get("notes", ""),
        planted=planted,
    )


def load_questions(folder: Path) -> list[Question]:
    """Every `*.toml` of the folder, in the order of the ids."""
    questions = [_read(path) for path in sorted(Path(folder).glob("*.toml"))]
    ids = [q.id for q in questions]
    if len(set(ids)) != len(ids):
        raise QuestionError("two files have the same id")
    return sorted(questions, key=lambda q: q.id)
