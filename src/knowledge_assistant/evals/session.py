"""A run folder: its settings (`run.json`), its scores (`scores.json`), its report (`report.md`), and the baseline.

A run folder holds:
- `run.json`: when, on which code, with which settings (model, prompt, search, judge) and which question set;
- `answers.jsonl` and `judgments.jsonl`: one line per question, appended as it is done (`runner.py`, `judging.py`);
- `scores.json` and `report.md`: made from those two by `write_scores`, again whenever asked.
The baseline is a run folder copied to `evals/baseline/` (in Git) when Ihor accepts it (story 6.5).
"""

import hashlib
import json
import shutil
import subprocess
from datetime import datetime
from pathlib import Path

from knowledge_assistant.answer.prompt import SYSTEM
from knowledge_assistant.config import Settings
from knowledge_assistant.evals.compare import GateResult, gate
from knowledge_assistant.evals.judge import JUDGE_VERSION
from knowledge_assistant.evals.judging import JUDGMENTS
from knowledge_assistant.evals.questions import Question
from knowledge_assistant.evals.report import run_report
from knowledge_assistant.evals.runner import ANSWERS, latest, read_records
from knowledge_assistant.evals.scoring import score_question, summarize

RUN = "run.json"
SCORES = "scores.json"
REPORT = "report.md"
KEPT = (RUN, ANSWERS, JUDGMENTS, SCORES, REPORT)


def _short_hash(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()[:12]


def set_hash(folder: Path) -> str:
    """A hash of every question file: two runs on the same set have the same hash."""
    return _short_hash("".join(p.name + p.read_text(encoding="utf-8") for p in sorted(Path(folder).glob("*.toml"))))


def _git(*arguments: str) -> str:
    try:
        return subprocess.run(["git", *arguments], capture_output=True, text=True, check=True).stdout.strip()
    except (OSError, subprocess.CalledProcessError):
        return ""


def judge_via(settings: Settings) -> str:
    """Where the judge runs, for the run's record: `claude-cli`, a provider name, or `openai-compatible` (a server by address)."""
    config = settings.eval
    if config.judge_backend == "claude-cli":
        return "claude-cli"
    return config.judge_provider or "openai-compatible"


def new_run(settings: Settings, folder: Path, *, mode: str, thinking: str | None, top: int) -> dict:
    """The settings of a run, written once when the folder is made; a resumed run keeps the first."""
    path = folder / RUN
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    folder.mkdir(parents=True, exist_ok=True)
    run = {
        "name": folder.name, "created": datetime.now().isoformat(timespec="seconds"),
        "commit": _git("rev-parse", "--short", "HEAD") or "unknown", "dirty": bool(_git("status", "--porcelain")),
        "mode": mode, "answer_provider": settings.llm.provider, "answer_model": settings.llm.answer_model,
        "keywords_provider": settings.llm.keywords_provider_name, "keywords_model": settings.llm.keywords_model_name, "thinking": thinking,
        "top": top, "depth": settings.eval.depth, "candidates": settings.search.candidates, "rrf_k": settings.search.rrf_k,
        "reranker": settings.models.reranker, "wiki": settings.wiki.model_dump(mode="json"),
        "prompt_hash": _short_hash(SYSTEM), "judge": settings.eval.judge_model, "judge_via": judge_via(settings), "judge_version": JUDGE_VERSION,
        "set_hash": set_hash(settings.eval.questions_dir),
    }  # fmt: skip
    path.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    return run


def set_judge(folder: Path, settings: Settings) -> None:
    """Grading again with another judge: the run now counts that judge's grades."""
    path = folder / RUN
    run = json.loads(path.read_text(encoding="utf-8"))
    run["judge"], run["judge_via"], run["judge_version"] = settings.eval.judge_model, judge_via(settings), JUDGE_VERSION
    path.write_text(json.dumps(run, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")


def read_scores(folder: Path) -> dict | None:
    path = folder / SCORES
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def write_scores(questions: list[Question], folder: Path, baseline: Path | None) -> tuple[dict, GateResult]:
    """Score the run from its saved answers and grades, gate it against the baseline, and write `scores.json` and `report.md`."""
    run = json.loads((folder / RUN).read_text(encoding="utf-8"))
    answers = latest(read_records(folder / ANSWERS))
    grades = latest(read_records(folder / JUDGMENTS))
    per_question = {}
    for question in questions:
        g = grades.get(question.id)
        if g and (g.get("judge"), g.get("version")) != (run["judge"], run["judge_version"]):
            g = None  # graded by another judge: not counted
        per_question[question.id] = score_question(question, answers.get(question.id), g) | {
            "type": question.type, "language": question.language,
        }  # fmt: skip
    summary = summarize(per_question)
    summary["failed"] = {qid: str(a["error"]) for qid, a in answers.items() if a.get("error") and qid in per_question}  # asked, not answered
    scores = {"run": run, "questions": per_question, "summary": summary}
    base = read_scores(baseline) if baseline is not None and baseline.resolve() != folder.resolve() else None
    result = gate(base, scores)
    scores["gate"] = {"passed": result.passed, "reasons": result.reasons, "baseline": base["run"]["name"] if base else None}
    (folder / SCORES).write_text(json.dumps(scores, indent=1, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / REPORT).write_text(run_report(scores, result), encoding="utf-8")
    return scores, result


def accept(folder: Path, baseline: Path) -> None:
    """Make the run the baseline: its files replace those in the baseline folder."""
    if not (folder / SCORES).exists():
        raise FileNotFoundError(f"{folder} has no {SCORES}: score it first")
    baseline.mkdir(parents=True, exist_ok=True)
    for name in KEPT:
        if (folder / name).exists():
            shutil.copyfile(folder / name, baseline / name)
