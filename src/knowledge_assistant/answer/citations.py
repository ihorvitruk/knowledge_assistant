"""Check the citation marks of an answer: every mark must point to a passage that was given (ADR 0007)."""

import re
from dataclasses import dataclass

# [1], [12], and [1, 2] or [1; 2]: digits separated by commas or semicolons. [i] and [citation needed] do not match.
_MARK = re.compile(r"\[\s*(\d+(?:\s*[,;]\s*\d+)*)\s*\]")


@dataclass(frozen=True)
class Citations:
    cited: list[int]  # the numbers of given passages that the answer cites, sorted, each once
    unknown: list[int]  # numbers in marks that match no given passage, sorted, each once


def check_citations(answer: str, given: int) -> Citations:
    """Which of the `given` passages (numbered 1 to `given`) the answer cites, and which marks point nowhere."""
    numbers = {int(n) for mark in _MARK.findall(answer) for n in re.split(r"[,;]", mark)}
    return Citations(
        cited=sorted(n for n in numbers if 1 <= n <= given),
        unknown=sorted(n for n in numbers if not 1 <= n <= given),
    )
