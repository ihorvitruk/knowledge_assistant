"""Compare local models on the numbers that decide the choice (plan step 15, ADRs 0002 and 0003).

Two measurements are cheap enough to repeat for every candidate, so they live here, apart from the full eval run:

- **speed and memory** on real prompts: the prompts of the baseline run (the rules, eight passages, the question),
  with thinking off, so the wait for the first token is the prefill and nothing else;
- **the keywords role**: does the model give valid keywords, and does the full-text search of Wikipedia then find
  the article that the hand search found?

The quality of the answers is measured by the normal `eval run` (one run per model) and the judge's by `eval judge-check`.
Everything that touches a service is passed in as a function, so the tests need no server.
"""

import json
import statistics
import time
from collections.abc import Callable
from dataclasses import asdict, dataclass, field
from datetime import datetime
from pathlib import Path

from knowledge_assistant.answer import build_messages
from knowledge_assistant.answer.sources import Source
from knowledge_assistant.config import Settings
from knowledge_assistant.evals.questions import Question
from knowledge_assistant.evals.searchscore import place_from_wiki_url
from knowledge_assistant.keywords import Keywords, KeywordsError
from knowledge_assistant.llm import Generation, LLMError, LoadedModel

RESULTS = "models.json"
REPORT = "report.md"


def with_models(settings: Settings, model: str) -> Settings:
    """The same settings with `model` as the answer model and as the keywords model; the original is not changed."""
    llm = settings.llm.model_copy(update={"answer_model": model, "keywords_model": model, "keywords_provider": None})
    return settings.model_copy(update={"llm": llm})


def pick_records(records: list[dict], count: int) -> list[dict]:
    """`count` records of the baseline, spread over the range of prompt lengths, shortest first; failed ones are left out."""
    good = sorted((r for r in records if r.get("error") is None and r.get("prompt_tokens")), key=lambda r: r["prompt_tokens"])
    if count >= len(good):
        return good
    if count == 1:
        return [good[len(good) // 2]]
    return [good[int(i * (len(good) - 1) / (count - 1) + 0.5)] for i in range(count)]


def messages_of(record: dict, question: str) -> list[dict]:
    """The messages the answer command built for a saved record: the rules, the passages it was given, the question."""
    sources = [
        Source(item["number"], item["kind"], item["title"], None, item["where"], item["link"], item["text"])
        for item in record["given"]
    ]
    return build_messages(question, sources)


@dataclass(frozen=True)
class SpeedRow:
    question: str
    prompt_tokens: int | None
    seconds_to_first_token: float | None
    prefill_tps: float | None  # prompt tokens read per second, while waiting for the first token
    completion_tokens: int | None
    write_tps: float | None  # tokens written per second after the first
    seconds_total: float


@dataclass
class SpeedResult:
    model: str
    runner: str | None = None  # Ollama's engine: "mlx" or "llamacpp"
    memory_gb: float | None = None  # what Ollama says the loaded model takes, after the last prompt
    load_seconds: float | None = None  # a cold load, from the first request
    rows: list[SpeedRow] = field(default_factory=list)
    error: str | None = None

    def median(self, name: str) -> float | None:
        values = [getattr(row, name) for row in self.rows if getattr(row, name) is not None]
        return statistics.median(values) if values else None

    def as_dict(self) -> dict:
        return {
            "model": self.model, "runner": self.runner, "memory_gb": self.memory_gb, "load_seconds": self.load_seconds,
            "error": self.error, "rows": [asdict(row) for row in self.rows],
            "median": {name: self.median(name) for name in ("seconds_to_first_token", "prefill_tps", "write_tps", "seconds_total")},
        }  # fmt: skip


def _row(question: str, generation: Generation) -> SpeedRow:
    first, tokens = generation.seconds_to_first_token, generation.prompt_tokens
    prefill = tokens / first if tokens and first else None
    return SpeedRow(
        question, tokens, first, prefill, generation.completion_tokens, generation.tokens_per_second, generation.seconds_total
    )


def measure_speed(
    model: str,
    prompts: list[tuple[str, list[dict]]],
    *,
    generate: Callable[[str, list[dict]], Generation],
    warm: Callable[[str], float],
    unload: Callable[[str], None],
    info: Callable[[str], LoadedModel | None],
) -> SpeedResult:
    """Load the model cold, answer each prompt, ask Ollama what the model takes, then unload it.

    A model that cannot be used is a result, not a crash: `error` says why and the comparison goes on.
    """
    result = SpeedResult(model)
    try:
        result.load_seconds = warm(model)
        for question, messages in prompts:
            result.rows.append(_row(question, generate(model, messages)))
        loaded = info(model)
        if loaded is not None:
            result.runner, result.memory_gb = loaded.runner, round(loaded.size_bytes / 1e9, 1)
    except LLMError as error:
        result.error = str(error)
    finally:
        try:
            unload(model)
        except LLMError:
            pass
    return result


@dataclass(frozen=True)
class KeywordsRow:
    question: str
    valid: bool  # the model gave usable keywords
    seconds: float
    query: str
    found: bool | None  # the hand-found article is among the articles the search returned; None if no keywords


@dataclass
class KeywordsResult:
    model: str
    rows: list[KeywordsRow] = field(default_factory=list)

    @property
    def valid_rate(self) -> float | None:
        return sum(r.valid for r in self.rows) / len(self.rows) if self.rows else None

    @property
    def found_rate(self) -> float | None:
        """Of the questions that got keywords, the share whose article the full-text search returned."""
        asked = [r for r in self.rows if r.found is not None]
        return sum(bool(r.found) for r in asked) / len(asked) if asked else None

    @property
    def median_seconds(self) -> float | None:
        return statistics.median(r.seconds for r in self.rows) if self.rows else None

    def as_dict(self) -> dict:
        return {
            "model": self.model, "valid_rate": self.valid_rate, "found_rate": self.found_rate,
            "median_seconds": self.median_seconds, "rows": [asdict(row) for row in self.rows],
        }  # fmt: skip


def measure_keywords(
    model: str,
    questions: list[Question],
    *,
    make: Callable[[str, str], Keywords],
    find: Callable[[str], list[str]],
    clock: Callable[[], float] = time.perf_counter,
) -> KeywordsResult:
    """Keywords of each question that has an article source, and whether the full-text search then returns that article.

    `make(model, question)` asks the model; `find(query)` returns the links of the articles Kiwix gives for the query.
    """
    result = KeywordsResult(model)
    for question in questions:
        articles = [s for s in question.sources if s.kind == "article"]
        if not articles:
            continue
        started = clock()
        try:
            keywords = make(model, question.question)
        except (KeywordsError, LLMError):
            result.rows.append(KeywordsRow(question.id, False, clock() - started, "", None))
            continue
        seconds = clock() - started
        places = [place_from_wiki_url(link) for link in find(keywords.query)]
        found = any(place.matches(article) for place in places for article in articles)
        result.rows.append(KeywordsRow(question.id, True, seconds, keywords.query, found))
    return result


def _number(value: float | None, digits: int = 1) -> str:
    return "–" if value is None else f"{value:.{digits}f}"


def report_lines(models: dict[str, dict]) -> list[str]:
    """The comparison as Markdown: one table for speed and memory, one for the keywords role, and what failed."""
    lines = [
        "# Model comparison", "",
        "Speed and memory: the same real prompts (the baseline's), thinking off, one cold load per model. "
        "Prefill is prompt tokens over the wait for the first token; writing is the tokens after the first over their time.", "",
        "| model | engine | memory GB | cold load s | prompt tokens | first token s | prefill tok/s | writing tok/s |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]  # fmt: skip
    failures = []
    for name, entry in models.items():
        speed = entry.get("speed")
        if not speed:
            continue
        if speed["error"]:
            failures.append(f"- {name}: {speed['error']}")
        middle = speed["median"]
        tokens = [row["prompt_tokens"] for row in speed["rows"] if row["prompt_tokens"]]
        lines.append(
            f"| {name} | {speed['runner'] or '–'} | {_number(speed['memory_gb'])} | {_number(speed['load_seconds'])} | "
            f"{min(tokens) if tokens else '–'}–{max(tokens) if tokens else '–'} | {_number(middle['seconds_to_first_token'])} | "
            f"{_number(middle['prefill_tps'])} | {_number(middle['write_tps'])} |"
        )  # fmt: skip
    lines += ["", "## Keywords role", "",
              "Questions with an article source: does the model give usable keywords, and does the Kiwix full-text search then return the article found by hand?", "",
              "| model | questions | valid keywords | article found | median s |", "| --- | --- | --- | --- | --- |"]  # fmt: skip
    for name, entry in models.items():
        words = entry.get("keywords")
        if words:
            lines.append(
                f"| {name} | {len(words['rows'])} | {_number(words['valid_rate'], 2)} | {_number(words['found_rate'], 2)} | {_number(words['median_seconds'])} |"
            )  # fmt: skip
    if failures:
        lines += ["", "## Failed", "", *failures]
    return lines + [""]


def save_results(folder: Path, *, speed: SpeedResult | None = None, keywords: KeywordsResult | None = None) -> Path:
    """Add one model's results to `models.json` (the others stay) and write `report.md` from the whole file."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / RESULTS
    saved = json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"models": {}}
    for part, key in ((speed, "speed"), (keywords, "keywords")):
        if part is not None:
            saved["models"].setdefault(part.model, {})[key] = part.as_dict()
    saved["updated"] = datetime.now().isoformat(timespec="seconds")
    path.write_text(json.dumps(saved, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    (folder / REPORT).write_text("\n".join(report_lines(saved["models"])), encoding="utf-8")
    return path
