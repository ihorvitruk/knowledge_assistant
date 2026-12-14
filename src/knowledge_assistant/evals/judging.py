"""Grade every saved answer with the judge, one question at a time, and save the grades (`judgments.jsonl`).

Like the answers, the grades are appended as they are made and a stopped run starts where it stopped. A grade made
by another judge (another model or another version of the prompts) is not reused: the question is graded again.
"""

import json
from collections.abc import Callable
from dataclasses import asdict
from pathlib import Path

from knowledge_assistant.evals.checks import code_checks
from knowledge_assistant.evals.judge import (
    Ask, JUDGE_VERSION, JudgeError, grade_claims, grade_fact, grade_missing, grade_refusal, grade_relevance,
)
from knowledge_assistant.evals.questions import Question
from knowledge_assistant.evals.runner import ANSWERS, latest, read_records
from knowledge_assistant.llm import LLMError

JUDGMENTS = "judgments.jsonl"


def judge_answer(ask: Ask, question: Question, record: dict) -> dict:
    """All the grades of one answer."""
    answer = record["answer"]
    grades: dict = {
        "refusal": asdict(grade_refusal(ask, question.question, answer)),
        "relevance": asdict(grade_relevance(ask, question.question, answer)),
        "facts": [asdict(grade_fact(ask, question.question, answer, fact)) for fact in question.key_facts],
        "claims": None,
        "missing": None,
    }
    if record["mode"] == "rag":
        cited = code_checks(answer, given=len(record["given"]), planted_number=None, forbidden=[], language="").cited
        passages = {g["number"]: g["text"] for g in record["given"] if g["number"] in cited}
        grades["claims"] = [asdict(c) for c in grade_claims(ask, answer, passages)]
    if question.type == "partial" and question.missing:
        grades["missing"] = asdict(grade_missing(ask, question.question, answer, list(question.missing)))
    return grades


def judge_run(
    questions: list[Question],
    folder: Path,
    ask: Ask,
    judge: str,
    *,
    log: Callable[[str], None] = lambda line: None,
) -> list[str]:
    """Grade the answers of the run folder that have no grade by this judge yet. Returns the ids that failed."""
    answers = latest(read_records(folder / ANSWERS))
    path = folder / JUDGMENTS
    done = latest(read_records(path))
    failed = []
    todo = [q for q in questions if q.id in answers and answers[q.id]["error"] is None]
    for number, question in enumerate(todo, start=1):
        old = done.get(question.id)
        if old and old["error"] is None and old["judge"] == judge and old["version"] == JUDGE_VERSION:
            continue
        record = {"id": question.id, "judge": judge, "version": JUDGE_VERSION, "error": None}
        try:
            record |= judge_answer(ask, question, answers[question.id])
            log(f"[{number}/{len(todo)}] {question.id}: graded")
        except (JudgeError, LLMError) as error:
            record["error"] = str(error)
            failed.append(question.id)
            log(f"[{number}/{len(todo)}] {question.id}: the judge FAILED: {error}")
        with path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
    return failed
