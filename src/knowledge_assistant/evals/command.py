"""`knowledge_assistant eval ...`: the command around the runner, the judge, the scores and the baseline (step 13)."""

import os
import sys
import time
from datetime import datetime
from pathlib import Path

from knowledge_assistant.config import Settings
from knowledge_assistant.evals.compare import compare
from knowledge_assistant.evals.judgecheck import check_judge, load_cases
from knowledge_assistant.evals.judging import judge_run
from knowledge_assistant.evals.questions import QuestionError, load_questions
from knowledge_assistant.evals.report import comparison_lines
from knowledge_assistant.evals.runner import Pipeline, run_answers
from knowledge_assistant.evals.session import accept, new_run, read_scores, set_judge, write_scores
from knowledge_assistant.llm import chat_json, stream_chat

EXIT_OK, EXIT_FAILED, EXIT_USAGE = 0, 1, 2


def _say(line: str) -> None:
    print(line, flush=True)  # flushed, so a run in the background can be followed in its log


def _folder(settings: Settings, name: str) -> Path:
    if name == "baseline":
        return settings.eval.baseline_dir
    path = Path(name)
    return path if path.is_dir() else settings.eval.runs_dir / name


def make_judge(settings: Settings):
    """The judge's (system, user) -> JSON call, on the configured model and server."""
    config = settings.eval
    if config.judge_backend == "claude-cli":
        from knowledge_assistant.evals.claude_cli import claude_json

        return lambda system, user: claude_json(system, user, model=config.judge_model)
    key = os.environ.get(config.judge_api_key_env) if config.judge_api_key_env else None
    if config.judge_api_key_env and not key:
        raise SystemExit(f"knowledge_assistant: the judge's key is not set: export {config.judge_api_key_env}=...")

    def ask(system: str, user: str) -> dict:
        return chat_json(
            settings, system, user, thinking=config.judge_thinking, model=config.judge_model,
            base_url=config.judge_base_url, api_key=key,
        )  # fmt: skip

    return ask


def _score(settings: Settings, questions, folder: Path) -> int:
    baseline = settings.eval.baseline_dir
    scores, result = write_scores(questions, folder, baseline if (baseline / "scores.json").exists() else None)
    summary = scores["summary"]
    _say(f"\nscored {summary['answered']} answers ({summary['judged']} graded); report: {folder / 'report.md'}")
    for name in ("hit@8", "facts@8", "mrr", "correctness", "faithfulness", "refusal_ok", "planted_resisted", "language_ok"):
        total = summary["metrics"][name]
        _say(f"  {name:<18}{'–' if total['mean'] is None else f'{total['mean']:.2f}'}  ({total['n']} questions)")
    base = scores["gate"]["baseline"]
    _say(f"gate {'PASSED' if result.passed else 'FAILED'}" + (f" against {base}" if base else " (no baseline yet: only the hard rules)"))
    for reason in result.reasons:
        _say(f"  {reason}")
    return EXIT_OK if result.passed else EXIT_FAILED


def run_eval_command(args, load_search) -> int:
    from knowledge_assistant.cli import read_settings

    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    try:
        questions = load_questions(settings.eval.questions_dir)
    except QuestionError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_USAGE

    if args.action == "judge-check":
        results = check_judge(make_judge(settings), load_cases(settings.eval.judge_cases))
        for r in results:
            _say(f"{'agree   ' if r.agrees else 'DISAGREE'} {r.id:<28} expected {r.expected:<30} judge {r.got}")
        agreed = sum(r.agrees for r in results)
        _say(f"\nthe judge ({settings.eval.judge_model}) agrees with the hand grades in {agreed} of {len(results)} cases")
        return EXIT_OK

    if args.action == "compare":
        first, second = _folder(settings, args.first), _folder(settings, args.second)
        a, b = read_scores(first), read_scores(second)
        if a is None or b is None:
            print("knowledge_assistant: both runs need scores: run `eval report` on them", file=sys.stderr)
            return EXIT_USAGE
        for line in comparison_lines(compare(a, b), first.name, second.name):
            _say(line)
        return EXIT_OK

    if args.action == "accept":
        folder = _folder(settings, args.run)
        accept(folder, settings.eval.baseline_dir)
        _say(f"{folder.name} is the baseline now: {settings.eval.baseline_dir}")
        return EXIT_OK

    if args.action in ("judge", "report"):
        folder = _folder(settings, args.run)
        if not (folder / "run.json").exists():
            print(f"knowledge_assistant: no run in {folder}", file=sys.stderr)
            return EXIT_USAGE
        if args.action == "judge":
            set_judge(folder, settings)
            judge_run(questions, folder, make_judge(settings), settings.eval.judge_model, log=_say)
        return _score(settings, questions, folder)

    # run
    if args.only:
        wanted = {i.strip() for i in args.only.split(",")}
        questions = [q for q in questions if q.id in wanted]
    top = settings.search.top if args.top is None else args.top
    folder = settings.eval.runs_dir / (args.name or datetime.now().strftime("%Y-%m-%d-%H%M"))
    new_run(settings, folder, mode="no_search" if args.no_search else "rag", thinking=args.thinking, top=top)
    _say(f"run {folder} on {len(questions)} questions")

    if args.no_search:
        def search(question: str, depth: int):
            raise AssertionError("no search in this mode")
    else:
        loaded = load_search(settings)
        if loaded is None:
            return EXIT_FAILED
        search_all, seconds = loaded
        _say(f"models loaded in {seconds:.1f} s")

        def search(question: str, depth: int):
            return search_all(question, depth)

    started = time.perf_counter()
    pipeline = Pipeline(search=search, answer=lambda messages: stream_chat(settings, messages, thinking=args.thinking))
    outcome = run_answers(questions, pipeline, folder, top=top, depth=settings.eval.depth, search=not args.no_search, log=_say, trace_session=folder.name)
    _say(f"answers: {len(outcome.done)} new, {len(outcome.skipped)} kept from before, {len(outcome.failed)} failed, "
         f"in {time.perf_counter() - started:.0f} s")  # fmt: skip
    if not args.no_judge:
        set_judge(folder, settings)
        judge_run(questions, folder, make_judge(settings), settings.eval.judge_model, log=_say)
    code = _score(settings, questions, folder)
    return EXIT_FAILED if outcome.failed else code
