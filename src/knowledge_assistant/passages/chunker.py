"""Cut a book into passages of about the same size, each with the address of its text.

How a passage is made (ADR 0004):

1. The text is cut into sentences, so a passage ends where a sentence ends.
2. Sentences are packed into a passage until the next one would not fit in the
   target size. A sentence that is longer than the target is cut at a space.
3. The next passage starts with the last sentences of the one before, as many as
   fit in the overlap size, so a thought that falls on a boundary appears whole
   in at least one passage.
4. A short tail is joined to the passage before it instead of standing alone.

A PDF is cut as one continuous text, because a sentence often runs from one page
to the next and a passage may cover two pages ("12-13"). An EPUB or DOCX is cut
section by section, and a passage never crosses a heading.
"""

import re
from bisect import bisect_right
from dataclasses import dataclass
from pathlib import Path

from knowledge_assistant.books.model import Book, Unit
from knowledge_assistant.config import PassageSettings
from knowledge_assistant.passages.sentences import sentence_spans
from knowledge_assistant.passages.tokens import TokenCounter

_BLANK_LINE = re.compile(r"\n\s*\n")


@dataclass(frozen=True)
class Passage:
    book: Path
    title: str
    author: str | None
    kind: str  # "page", "section" or "file"
    location: str  # "12", "12-13", "First chapter > Water", or ""
    text: str
    tokens: int
    index: int  # the number of the passage in its book, from 0


@dataclass(frozen=True)
class _Sentence:
    text: str
    tokens: int
    first_page: str | None  # page labels, for a PDF
    last_page: str | None
    starts_paragraph: bool


@dataclass(frozen=True)
class _Stream:
    """Text that is cut as one piece: the pages of a PDF, or one section of an EPUB."""

    kind: str
    label: str
    sentences: list[_Sentence]


def _join_lines(text: str) -> str:
    """Join the lines of a PDF page into one line of text, repairing words split by a hyphen."""
    joined = ""
    for line in (raw.strip() for raw in text.split("\n")):
        if not line:
            continue
        if not joined:
            joined = line
        elif joined.endswith("­"):
            joined = joined[:-1] + line
        elif joined.endswith("-") and len(joined) > 1 and joined[-2].isalpha():
            # "min-" + "utes" is one word; "Anglo-" + "Saxon" is one hyphenated word.
            joined = joined[:-1] + line if line[0].islower() else joined + line
        else:
            joined += " " + line
    return joined


def _raw_streams(book: Book) -> list[tuple[str, str, list[tuple[str, str | None, str | None, bool]]]]:
    """For each stream: its kind, its label and its sentences as (text, first page, last page, new paragraph)."""
    units = list(book.units)
    if units and all(unit.kind == "page" for unit in units):
        pages = [_join_lines(unit.text) for unit in units]
        starts: list[int] = []
        text = ""
        for page in pages:
            text += (" " if text else "") + page
            starts.append(len(text) - len(page))
        sentences = []
        for start, end in sentence_spans(text):
            first = bisect_right(starts, start) - 1
            last = bisect_right(starts, end - 1) - 1
            sentences.append((text[start:end], units[first].label, units[last].label, False))
        return [("page", "", sentences)]

    streams = []
    for unit in units:
        sentences = []
        for paragraph_number, paragraph in enumerate(_BLANK_LINE.split(unit.text)):
            normalised = " ".join(paragraph.split())
            for number, (start, end) in enumerate(sentence_spans(normalised)):
                new_paragraph = paragraph_number > 0 and number == 0
                sentences.append((normalised[start:end], None, None, new_paragraph))
        if sentences:
            streams.append((unit.kind, unit.label, sentences))
    return streams


def _split_long(sentence: _Sentence, target: int, count_tokens: TokenCounter) -> list[_Sentence]:
    """Cut a sentence that is longer than the target at spaces, into pieces of about the target."""
    budget = max(1, int(target * len(sentence.text) / sentence.tokens))
    pieces: list[str] = []
    current = ""
    for word in sentence.text.split(" "):
        if current and len(current) + 1 + len(word) > budget:
            pieces.append(current)
            current = word
        else:
            current = f"{current} {word}" if current else word
    pieces.append(current)

    counts = count_tokens(pieces)
    return [
        _Sentence(text, tokens, sentence.first_page, sentence.last_page, sentence.starts_paragraph and i == 0)
        for i, (text, tokens) in enumerate(zip(pieces, counts, strict=True))
    ]


def _overlap_tail(sentences: list[_Sentence], overlap: int) -> list[_Sentence]:
    """The last sentences that fit in `overlap` tokens."""
    tail: list[_Sentence] = []
    total = 0
    for sentence in reversed(sentences):
        if total + sentence.tokens > overlap:
            break
        tail.append(sentence)
        total += sentence.tokens
    return list(reversed(tail))


def _pack(sentences: list[_Sentence], settings: PassageSettings, count_tokens: TokenCounter) -> list[list[_Sentence]]:
    target = settings.target_tokens
    pieces: list[_Sentence] = []
    for sentence in sentences:
        pieces.extend(_split_long(sentence, target, count_tokens) if sentence.tokens > target else [sentence])

    packed: list[tuple[list[_Sentence], int]] = []  # (sentences, how many at the start are overlap)
    current: list[_Sentence] = []
    carried = 0
    for piece in pieces:
        used = sum(s.tokens for s in current)
        if current and len(current) > carried and used + piece.tokens > target:
            packed.append((current, carried))
            current = _overlap_tail(current, settings.overlap_tokens)
            carried = len(current)
            if sum(s.tokens for s in current) + piece.tokens > target:
                current, carried = [], 0
        current.append(piece)
    if len(current) > carried:
        packed.append((current, carried))

    # A short tail is joined to the passage before it.
    if len(packed) >= 2:
        last, last_carried = packed[-1]
        new_sentences = last[last_carried:]
        if sum(s.tokens for s in new_sentences) < settings.min_tokens:
            packed.pop()
            packed[-1][0].extend(new_sentences)
    return [sentences for sentences, _ in packed]


def _text(sentences: list[_Sentence]) -> str:
    text = sentences[0].text
    for sentence in sentences[1:]:
        text += ("\n\n" if sentence.starts_paragraph else " ") + sentence.text
    return text


def _location(kind: str, label: str, sentences: list[_Sentence]) -> str:
    if kind != "page":
        return label
    first = next(s.first_page for s in sentences if s.first_page)
    last = next(s.last_page for s in reversed(sentences) if s.last_page)
    return first if first == last else f"{first}-{last}"


def make_passages(book: Book, count_tokens: TokenCounter, settings: PassageSettings) -> list[Passage]:
    raw_streams = _raw_streams(book)

    # Count the tokens of every sentence in one batch: it is much faster than one by one.
    texts = [text for _, _, sentences in raw_streams for text, *_ in sentences]
    counts = iter(count_tokens(texts))

    groups: list[tuple[str, str, list[_Sentence]]] = []
    for kind, label, sentences in raw_streams:
        counted = [_Sentence(text, next(counts), first, last, new) for text, first, last, new in sentences]
        for packed in _pack(counted, settings, count_tokens):
            groups.append((kind, label, packed))

    passage_texts = [_text(sentences) for _, _, sentences in groups]
    passage_tokens = count_tokens(passage_texts)  # counted again on the final text
    return [
        Passage(
            book.path, book.title, book.author, kind, _location(kind, label, sentences),
            text, tokens, index,
        )
        for index, ((kind, label, sentences), text, tokens) in enumerate(
            zip(groups, passage_texts, passage_tokens, strict=True)
        )
    ]  # fmt: skip
