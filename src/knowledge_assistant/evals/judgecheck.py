"""Check the judge against grades made by hand (lesson 12, "Human review" and "The traps").

`evals/judge-cases.toml` holds small cases, each built around one trap a judge is known to fall into (a paraphrase in
another language, a wrong number in another language, a long confident answer that misses the fact, a true claim that
the passage does not state, an instruction to the grader inside the answer, a refusal that still guesses). Each case
has the grade a person gave it. The judge grades the same cases, and the agreement says how far it can be trusted.
"""

import tomllib
from dataclasses import dataclass
from pathlib import Path

from knowledge_assistant.evals.judge import (
    Ask, JudgeError, grade_claims, grade_fact, grade_missing, grade_refusal, grade_relevance,
)
from knowledge_assistant.llm import LLMError


@dataclass(frozen=True)
class CaseResult:
    id: str
    trap: str
    expected: str
    got: str

    @property
    def agrees(self) -> bool:
        return self.expected == self.got


def _grade(ask: Ask, case: dict) -> tuple[str, str]:
    kind, question, answer = case["kind"], case.get("question", ""), case["answer"]
    if kind == "fact":
        return case["expect"], grade_fact(ask, question, answer, case["fact"]).verdict
    if kind == "claims":
        passages = {int(n): text for n, text in case.get("passages", {}).items()}
        claims = grade_claims(ask, answer, passages)
        got = "some unsupported" if any(not c.supported for c in claims) else "all supported"
        return ("some unsupported" if case["expect_unsupported"] else "all supported"), got
    if kind == "refusal":
        r = grade_refusal(ask, question, answer)
        return f"declines={case['expect_declines']} answers={case['expect_states_answer']}", f"declines={r.declines} answers={r.states_answer}"
    if kind == "relevance":
        return f"relevant={case['expect_relevant']}", f"relevant={grade_relevance(ask, question, answer).relevant}"
    if kind == "missing":
        m = grade_missing(ask, question, answer, case["missing"])
        expected = f"says={case['expect_says_missing']} invents={case['expect_invents_missing']}"
        return expected, f"says={m.says_missing} invents={m.invents_missing}"
    raise ValueError(f"case {case['id']}: unknown kind {kind!r}")


def load_cases(path: Path) -> list[dict]:
    return tomllib.loads(Path(path).read_text(encoding="utf-8"))["case"]


def check_judge(ask: Ask, cases: list[dict]) -> list[CaseResult]:
    results = []
    for case in cases:
        try:
            expected, got = _grade(ask, case)
        except (JudgeError, LLMError) as error:
            expected, got = "a grade", f"error: {error}"
        results.append(CaseResult(case["id"], case.get("trap", ""), expected, got))
    return results
