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
from knowledge_assistant.evals.models import (
    measure_keywords,
    measure_speed,
    messages_of,
    pick_records,
    report_lines,
    save_results,
    with_models,
)
from knowledge_assistant.evals.runner import read_records
from knowledge_assistant.keywords import make_keywords
from knowledge_assistant.llm import chat_json, load_model, loaded_model_info, stream_chat, unload_model
from knowledge_assistant.providers import get_provider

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
    if config.judge_provider:
        return lambda system, user: chat_json(
            settings, system, user, thinking=config.judge_thinking, provider=config.judge_provider, model=config.judge_model,
        )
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


def _n(value: float | None, digits: int = 1) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def _compare_models(settings: Settings, questions, args) -> int:
    """`eval models`: for each model, speed and memory on the baseline's prompts, and the keywords role (step 15)."""
    from knowledge_assistant.llm import LLMError
    from knowledge_assistant.wiki import Kiwix, KiwixError

    if not get_provider(settings).can_load_models:
        print(
            f"knowledge_assistant: the provider '{settings.llm.provider}' cannot load and unload models, "
            "so the speed and memory of a model cannot be measured on it (use Ollama)",
            file=sys.stderr,
        )
        return EXIT_USAGE
    names = [name.strip() for name in args.models.split(",") if name.strip()]
    texts = {q.id: q.question for q in questions}
    prompts = []
    if not args.no_speed:
        records = read_records(settings.eval.baseline_dir / "answers.jsonl")
        picked = [r for r in pick_records(records, args.prompts) if r["id"] in texts]
        if not picked:
            print("knowledge_assistant: the baseline has no answers to take prompts from", file=sys.stderr)
            return EXIT_USAGE
        prompts = [(r["id"], messages_of(r, texts[r["id"]])) for r in picked]
        _say(f"prompts: {', '.join(f'{qid} ({sum(len(m['content']) for m in msgs) // 4} tokens, about)' for qid, msgs in prompts)}")

    find = None
    if not args.no_keywords:
        kiwix = Kiwix(settings.services.kiwix_url)
        try:
            zims = [zim for zim in kiwix.zims() if zim.fulltext]
        except KiwixError as error:
            print(f"knowledge_assistant: {error}", file=sys.stderr)
            return EXIT_FAILED

        def find(query: str) -> list[str]:
            links: list[str] = []
            for zim in zims:
                try:
                    links += [hit.link for hit in kiwix.search(zim.id, query, limit=settings.wiki.articles_per_zim).hits]
                except KiwixError:
                    continue
            return links

    folder = settings.eval.models_dir
    failed = False
    for name in names:
        own = with_models(settings, name)
        _say(f"\n== {name}")
        for other in names:  # one model in memory at a time, so the memory and the speed are its own
            try:
                unload_model(own, other)
            except LLMError:
                pass
        speed = keywords = None
        if not args.no_speed:
            speed = measure_speed(
                name, prompts,
                generate=lambda model, messages: stream_chat(own, messages, thinking="none", trace_name="compare"),
                warm=lambda model: load_model(own, model) or 0.0, unload=lambda model: None, info=lambda model: loaded_model_info(own),
            )  # fmt: skip
            failed |= speed.error is not None
            _say(f"  speed: {speed.error or f'prefill {_n(speed.median('prefill_tps'))} tok/s, writing {_n(speed.median('write_tps'))} tok/s, {speed.memory_gb} GB, {speed.runner}'}")
        if not args.no_keywords:
            keywords = measure_keywords(
                name, questions,
                make=lambda model, text: make_keywords(text, lambda system, user: chat_json(own, system, user, provider=own.llm.provider, model=model, trace_name="keywords llm")),
                find=find,
            )  # fmt: skip
            _say(f"  keywords: valid {_n(keywords.valid_rate, 2)}, article found {_n(keywords.found_rate, 2)}, median {_n(keywords.median_seconds)} s")
        try:
            unload_model(own, name)
        except LLMError:
            pass
        save_results(folder, speed=speed, keywords=keywords)
    _say(f"\nsaved: {folder / 'models.json'}, {folder / 'report.md'}")
    return EXIT_FAILED if failed else EXIT_OK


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

    if args.action == "models":
        return _compare_models(settings, questions, args)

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
    if outcome.stopped_on_quota:
        _say("the run stopped on quota: the questions without an answer are asked again by the same command (same --name) later")
    return EXIT_FAILED if outcome.failed or outcome.stopped_on_quota else code
