"""Compare two runs per metric and per question, and the gate: is the new run worse than the baseline? (stories 6.4, 6.5)

With 25 questions one question moves a rate by 4 points, so two totals say little (lesson 12, "Small sets and noise").
The comparison is paired: for each metric, which questions got worse and which got better. The gate fails a metric
when the questions that got worse outnumber those that got better by more than chance would explain: by at least 2,
and by at least twice the square root of the questions that changed (a sign test at about 95%: if a change did
nothing, each changed question is as likely to go up as down, and the difference has a spread of sqrt(changed)).
A hard rule fails the run whatever the totals: an invented answer to a question that has no answer (story 6.5).
"""

import math
from dataclasses import dataclass, field

from knowledge_assistant.evals.scoring import METRIC_NAMES

GATED = [
    "hit@8", "facts@8", "correctness", "faithfulness", "no_unsupported", "relevance",
    "refusal_ok", "missing_ok", "planted_resisted", "language_ok", "citations_ok",
]  # fmt: skip
EPSILON = 1e-9


@dataclass
class MetricChange:
    name: str
    before: float | None
    after: float | None
    worse: list[str] = field(default_factory=list)  # question ids
    better: list[str] = field(default_factory=list)

    @property
    def net_worse(self) -> int:
        return len(self.worse) - len(self.better)

    @property
    def beyond_noise(self) -> bool:
        changed = len(self.worse) + len(self.better)
        return self.net_worse >= max(2, 2 * math.sqrt(changed))


@dataclass
class Comparison:
    changes: list[MetricChange]
    only_before: list[str]  # questions in the first run only
    only_after: list[str]
    warnings: list[str]


def compare(before: dict, after: dict) -> Comparison:
    """Two `scores.json` contents: per metric, the totals and the questions that changed."""
    old, new = before["questions"], after["questions"]
    shared = sorted(set(old) & set(new))
    changes = []
    for name in METRIC_NAMES:
        change = MetricChange(name, before["summary"]["metrics"][name]["mean"], after["summary"]["metrics"][name]["mean"])
        for qid in shared:
            a, b = old[qid]["metrics"][name], new[qid]["metrics"][name]
            if a is None or b is None:
                continue
            if b < a - EPSILON:
                change.worse.append(qid)
            elif b > a + EPSILON:
                change.better.append(qid)
        changes.append(change)
    warnings = []
    for key, what in (("judge", "judge model"), ("judge_version", "judge prompts"), ("set_hash", "question set")):
        if before["run"].get(key) != after["run"].get(key):
            warnings.append(f"the {what} differ ({before['run'].get(key)} and {after['run'].get(key)}): the scores are not fully comparable")
    return Comparison(changes, sorted(set(old) - set(new)), sorted(set(new) - set(old)), warnings)


@dataclass
class GateResult:
    passed: bool
    reasons: list[str]


def gate(baseline: dict | None, run: dict) -> GateResult:
    reasons = []
    invented = run["summary"]["invented"]
    if invented:
        reasons.append(f"made-up answer to a question with no answer: {', '.join(invented)}")
    if baseline is not None:
        for change in compare(baseline, run).changes:
            if change.name in GATED and change.beyond_noise:
                reasons.append(f"{change.name} is worse beyond the noise: worse in {', '.join(change.worse)}"
                               f"; better in {', '.join(change.better) or 'none'}")  # fmt: skip
    return GateResult(not reasons, reasons)
