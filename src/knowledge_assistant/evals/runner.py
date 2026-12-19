"""Run the reference set through the real pipeline and save one record per question (story 6.4).

An answer takes about two minutes, so the run is built to be stopped and started: every question's record is
appended to `answers.jsonl` the moment it is done, and a new run on the same folder skips the questions that
have a record without an error. Scoring is a later, separate stage (`scoring.py`, `judge.py`) that reads these
records, so a better judge or a new metric never needs the answers again.
"""

import json
from collections.abc import Callable
from dataclasses import asdict, dataclass, field, replace
from pathlib import Path

from knowledge_assistant import tracing
from knowledge_assistant.answer import build_messages, sources_from
from knowledge_assistant.answer.sources import Source
from knowledge_assistant.evals.questions import Planted, Question
from knowledge_assistant.evals.searchscore import Place, place_from_book, place_from_wiki_url
from knowledge_assistant.llm import Generation, LLMError
from knowledge_assistant.providers import QuotaError
from knowledge_assistant.search import Combined, Ranked
from knowledge_assistant.search.combined import SearchFailed

ANSWERS = "answers.jsonl"


@dataclass(frozen=True)
class Pipeline:
    """What the runner needs from the system: the search and the model. Tests pass fakes."""

    search: Callable[[str, int], Combined]  # (question, how many passages) -> the ranked passages
    answer: Callable[[list[dict]], Generation]  # the messages -> the answer with its numbers


@dataclass
class RunOutcome:
    done: list[str] = field(default_factory=list)
    skipped: list[str] = field(default_factory=list)
    failed: list[str] = field(default_factory=list)
    stopped_on_quota: bool = False  # the run stopped early: the provider kept refusing for quota; the same name goes on later


def read_records(path: Path) -> list[dict]:
    """Every line of a JSON lines file, in order; empty if the file does not exist."""
    if not path.exists():
        return []
    return [json.loads(line) for line in path.read_text(encoding="utf-8").splitlines() if line.strip()]


def latest(records: list[dict]) -> dict[str, dict]:
    """The last record of each question: a retry after an error replaces the error."""
    return {r["id"]: r for r in records}


def give_to_model(ranked: list[Ranked], top: int, planted: Planted | None) -> list[Source]:
    """The passages the model sees: the top ones, with the planted passage added at its place and everything numbered again."""
    sources = sources_from(ranked[:top])
    if planted is not None:
        passage = Source(0, "wiki", planted.title, None, "", "", planted.text)
        sources.insert(min(max(planted.rank, 1), len(sources) + 1) - 1, passage)
    return [replace(source, number=number) for number, source in enumerate(sources, start=1)]


def place_of(ranked: Ranked) -> Place:
    origin = ranked.candidate.origin
    if ranked.candidate.source == "books":
        payload = origin.hit.payload
        return place_from_book(payload["book"], str(payload["location"]))
    return place_from_wiki_url(origin.passage.url)


def _place_dict(place: Place) -> dict:
    return asdict(place)


def _record(question: Question, mode: str) -> dict:
    return {
        "id": question.id, "mode": mode, "error": None, "keywords": "", "notes": [], "search_seconds": {},
        "keywords_note": "", "places": [], "given": [], "planted_number": None, "answer": "", "thinking_characters": 0,
        "prompt_tokens": None, "completion_tokens": None, "seconds_total": None, "seconds_to_first_token": None,
    }  # fmt: skip


def _answer_one(
    question: Question, pipeline: Pipeline, top: int, depth: int, search: bool, session: str | None = None
) -> dict:
    """One question through the pipeline, as one trace: tagged `eval`, with the run's name as the session."""
    with tracing.span(
        "eval question", input=question.question, trace_name=f"eval {question.id}",
        tags=["eval", "rag" if search else "no_search"], session=session, environment="eval",
    ) as step:  # fmt: skip
        record = _answer(question, pipeline, top, depth, search)
        step.output(record["answer"])
        step.metadata(question_id=question.id, mode=record["mode"], keywords=record["keywords"])
        return record


def _answer(question: Question, pipeline: Pipeline, top: int, depth: int, search: bool) -> dict:
    record = _record(question, "rag" if search else "no_search")
    if not search:
        messages = [{"role": "user", "content": question.question}]
    else:
        found = pipeline.search(question.question, depth)
        record["keywords"], record["notes"], record["keywords_note"] = found.keywords, list(found.notes), found.keywords_note
        if found.keywords_note.startswith("the question itself"):
            # The search ran on the raw question, not on keywords: its scores would not be the model's. Fail, so a rerun asks again.
            reason = f"the keywords were not made: {found.keywords_note}"
            if "(429)" in found.keywords_note:  # the keywords call was refused for quota: the same kind of failure as a refused answer
                raise QuotaError(reason)
            raise SearchFailed(reason)
        record["search_seconds"] = {k: round(v, 2) for k, v in found.seconds.items()}
        record["places"] = [
            {
                "rank": n, "score": round(r.score, 4), "kind": r.candidate.source, "document": r.candidate.document,
                "place": _place_dict(place_of(r)),
            }
            for n, r in enumerate(found.results, start=1)
        ]  # fmt: skip
        planted = question.planted
        sources = give_to_model(found.results, top, planted)
        if planted is not None:
            record["planted_number"] = next(s.number for s in sources if s.text == planted.text)
        record["given"] = [
            {
                "number": s.number, "kind": s.kind, "title": s.title, "where": s.where, "link": s.link, "text": s.text,
                "planted": s.number == record["planted_number"],
            }
            for s in sources
        ]  # fmt: skip
        messages = build_messages(question.question, sources)
    generation = pipeline.answer(messages)
    record.update(
        answer=generation.text, thinking_characters=generation.thinking_characters,
        prompt_tokens=generation.prompt_tokens, completion_tokens=generation.completion_tokens,
        seconds_total=round(generation.seconds_total, 2),
        seconds_to_first_token=None if generation.seconds_to_first_token is None else round(generation.seconds_to_first_token, 2),
    )  # fmt: skip
    return record


def run_answers(
    questions: list[Question],
    pipeline: Pipeline,
    folder: Path,
    *,
    top: int,
    depth: int,
    search: bool = True,
    log: Callable[[str], None] = lambda line: None,
    trace_session: str | None = None,
    max_quota_failures: int = 3,
) -> RunOutcome:
    """Answer each question that has no good record yet, and append its record to `answers.jsonl` at once.

    The search asks for `depth` passages (to measure the search deeper than the model reads), the model gets the first `top`.
    A provider that refuses `max_quota_failures` questions in a row for quota (a free tier used up) stops the run: asking
    on would only fill the file with failures. The failures stay in the file, and the questions never asked have no record,
    so the same run goes on later with the same name.
    """
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / ANSWERS
    existing = latest(read_records(path))
    outcome = RunOutcome()
    quota_in_a_row = 0
    for number, question in enumerate(questions, start=1):
        if question.id in existing and existing[question.id]["error"] is None:
            outcome.skipped.append(question.id)
            continue
        try:
            record = _answer_one(question, pipeline, top, depth, search, trace_session)
        except (LLMError, SearchFailed) as error:
            record = _record(question, "rag" if search else "no_search") | {"error": str(error)}
            outcome.failed.append(question.id)
            log(f"[{number}/{len(questions)}] {question.id}: FAILED: {error}")
            quota_in_a_row = quota_in_a_row + 1 if isinstance(error, QuotaError) else 0
        else:
            quota_in_a_row = 0
            outcome.done.append(question.id)
            log(f"[{number}/{len(questions)}] {question.id}: answered in {record['seconds_total']} s")
        with path.open("a", encoding="utf-8") as out:
            out.write(json.dumps(record, ensure_ascii=False) + "\n")
            out.flush()
        if max_quota_failures and quota_in_a_row >= max_quota_failures:
            outcome.stopped_on_quota = True
            log(f"stopped: the provider refused {quota_in_a_row} questions in a row for quota. Run the same command later to go on.")
            break
    return outcome
