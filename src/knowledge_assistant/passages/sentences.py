"""Cut text into sentences, so a passage never ends in the middle of one.

This is a rule of thumb, not grammar. A sentence ends at a full stop, question
mark, exclamation mark or ellipsis (with any closing quote or bracket) followed
by a space and then something that does not start in lower case. A full stop
after an abbreviation or an initial ("Dr.", "e.g.", "J.") does not end one.
A blank line always does, so a heading or a list item that has no full stop
stays apart from the text after it. It is wrong now and then; a mistake moves
a passage boundary by a few words and does no harm.
"""

import re

CLOSERS = "\"'’”)]}»"
# Titles, Latin abbreviations and references that end in a full stop inside a sentence.
ABBREVIATIONS = frozenset(
    {
        "mr", "mrs", "ms", "dr", "prof", "sr", "jr", "st", "vs", "e.g", "i.e", "cf", "al",
        "fig", "figs", "eq", "eqs", "p", "pp", "vol", "ch", "ed", "approx", "inc", "ltd", "co",
        "dept", "gen", "col", "lt", "capt", "sgt", "cpl", "pvt", "ft", "oz", "lb", "lbs",
    }
)  # fmt: skip

# A run of end marks and closers, followed by a space (looked at, not taken).
_END = re.compile(r"[.!?…]+[" + re.escape(CLOSERS) + r"]*(?=\s)")
# Full-width marks of Chinese and Japanese text, which is written without a space after them.
_END_FULL_WIDTH = re.compile(r"[。！？]+[" + re.escape(CLOSERS) + r"]*")
_BLANK_LINE = re.compile(r"\n\s*\n")
_INITIALS = re.compile(r"(?:[A-Za-z]\.)*[A-Za-z]")  # "J", "U.S", "e.g"


def _word_before(text: str, position: int) -> str:
    """The word that ends right before `position`. Only a few characters are looked at, so a
    book-sized text is not copied for every full stop (that made the splitter quadratic)."""
    window = text[max(0, position - 40) : position]
    if not window or window[-1].isspace():
        return ""
    return window.split()[-1]


def _is_abbreviation(text: str, mark_start: int) -> bool:
    """Is the full stop at mark_start the end of an abbreviation or an initial?"""
    word = _word_before(text, mark_start).lstrip("\"'([{\u2018\u201c")
    if word.lower() in ABBREVIATIONS:
        return True
    return bool(_INITIALS.fullmatch(word)) and (len(word) == 1 and word.isupper() or "." in word)


def sentence_spans(text: str) -> list[tuple[int, int]]:
    """The (start, end) of each sentence in `text`, which is one paragraph with single spaces."""
    starts = [0]

    for match in _END.finditer(text):
        after = match.end()
        while after < len(text) and text[after].isspace():
            after += 1
        if after >= len(text) or text[after].islower():
            continue
        if match.group().rstrip(CLOSERS) == "." and _is_abbreviation(text, match.start()):
            continue
        starts.append(after)

    for match in _END_FULL_WIDTH.finditer(text):
        after = match.end()
        while after < len(text) and text[after].isspace():
            after += 1
        if after < len(text):
            starts.append(after)

    starts = sorted(set(starts))
    ends = starts[1:] + [len(text)]
    return [
        (start, start + len(text[start:end].rstrip()))
        for start, end in zip(starts, ends, strict=True)
        if text[start:end].strip()
    ]


def split_sentences(text: str) -> list[str]:
    """The sentences of `text`. Blank lines separate paragraphs; other line breaks are spaces."""
    sentences: list[str] = []
    for paragraph in _BLANK_LINE.split(text):
        normalised = " ".join(paragraph.split())
        sentences.extend(normalised[start:end] for start, end in sentence_spans(normalised))
    return sentences
