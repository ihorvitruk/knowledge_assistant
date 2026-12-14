import json

import pytest

from knowledge_assistant.answer import build_messages
from knowledge_assistant.answer.sources import Source
from knowledge_assistant.config import load_settings
from knowledge_assistant.evals.models import (
    KeywordsRow,
    SpeedRow,
    measure_keywords,
    measure_speed,
    messages_of,
    pick_records,
    report_lines,
    save_results,
    with_models,
)
from knowledge_assistant.evals.questions import Question, SourceRef
from knowledge_assistant.keywords import Keywords, KeywordsError
from knowledge_assistant.llm import Generation, LLMError, LoadedModel


def record(qid: str, tokens: int) -> dict:
    given = [{"number": 1, "kind": "wiki", "title": "Water", "where": "zim > Intro", "link": "http://k/content/z/Water", "text": "Water boils.", "planted": False}]
    return {"id": qid, "prompt_tokens": tokens, "given": given, "error": None}


def question(qid: str, *sources: SourceRef) -> Question:
    return Question(id=qid, question=f"Question {qid}?", language="en", type="one_source", key_facts=("a",), sources=sources)


def test_the_prompts_are_picked_across_the_range_of_lengths():
    records = [record(f"q{n:02d}", tokens) for n, tokens in enumerate([100, 900, 500, 300, 700, 200, 800, 400, 600, 1000], start=1)]

    picked = pick_records(records, 3)

    assert [r["prompt_tokens"] for r in picked] == [100, 600, 1000]


def test_fewer_records_than_asked_gives_all_of_them_and_errors_are_left_out():
    records = [record("q01", 500), record("q02", 100) | {"error": "boom"}, record("q03", 300)]

    assert [r["id"] for r in pick_records(records, 5)] == ["q03", "q01"]


def test_the_messages_are_the_ones_the_answer_command_builds():
    picked = record("q01", 500)
    wanted = build_messages("Question q01?", [Source(1, "wiki", "Water", None, "zim > Intro", "http://k/content/z/Water", "Water boils.")])

    assert messages_of(picked, "Question q01?") == wanted


def test_settings_for_a_model_change_only_the_models():
    settings = load_settings()

    changed = with_models(settings, "other:1b")

    assert changed.ollama.answer_model == "other:1b" and changed.ollama.keywords_model == "other:1b"
    assert settings.ollama.answer_model == "ornith:35b"  # the original is not touched


def generation(prompt: int, first: float, completion: int, total: float) -> Generation:
    return Generation(text="x", prompt_tokens=prompt, completion_tokens=completion, seconds_to_first_token=first, seconds_total=total)


def test_speed_is_prompt_tokens_over_the_wait_and_the_rest_over_the_writing():
    calls = []

    def generate(model, messages):
        calls.append(model)
        return generation(3000, 50.0, 101, 60.0)

    result = measure_speed(
        "m:1", [("q01", [{"role": "user", "content": "x"}])], generate=generate, warm=lambda model: 4.5,
        unload=lambda model: None, info=lambda model: LoadedModel(18_000_000_000, 18_000_000_000, 32768, "mlx"),
    )  # fmt: skip

    row = result.rows[0]
    assert (row.prefill_tps, row.write_tps) == (60.0, 10.0)  # 3000 / 50 s; (101 - 1) / (60 - 50) s
    assert (result.model, result.runner, result.load_seconds, result.memory_gb) == ("m:1", "mlx", 4.5, 18.0)
    assert calls == ["m:1"]


def test_the_median_of_the_rows_is_the_summary():
    answers = iter([generation(1000, 10.0, 50, 12.45), generation(2000, 40.0, 50, 44.9), generation(3000, 90.0, 50, 99.8)])

    result = measure_speed(
        "m", [("a", []), ("b", []), ("c", [])], generate=lambda model, messages: next(answers),
        warm=lambda model: 1.0, unload=lambda model: None, info=lambda model: None,
    )  # fmt: skip

    assert [round(r.prefill_tps, 1) for r in result.rows] == [100.0, 50.0, 33.3]
    assert result.median("prefill_tps") == pytest.approx(50.0)
    assert result.median("write_tps") == pytest.approx(10.0)  # 49 tokens in 4.9 s is the middle row
    assert result.memory_gb is None and result.runner is None  # Ollama did not say


def test_a_model_that_fails_is_recorded_and_the_others_go_on():
    def generate(model, messages):
        raise LLMError("the model 'x' is not installed in Ollama")

    result = measure_speed("x", [("q01", [])], generate=generate, warm=lambda model: 1.0, unload=lambda model: None, info=lambda model: None)

    assert result.rows == [] and "not installed" in result.error


def test_a_warm_up_error_is_recorded_too():
    def warm(model):
        raise LLMError("cannot reach Ollama")

    result = measure_speed("x", [("q01", [])], generate=lambda m, x: None, warm=warm, unload=lambda model: None, info=lambda model: None)

    assert "cannot reach" in result.error


ARTICLE = SourceRef("article", (1,), zim="zim_a", path="Water")


def test_keywords_count_the_articles_the_full_text_search_finds():
    questions = [question("q01", ARTICLE), question("q02", ARTICLE), question("q03", SourceRef("book", (1,), book="b.pdf", pages=(1, 2)))]

    def make(model, text):
        if text == "Question q02?":
            raise KeywordsError("the model did not give any keywords")
        return Keywords(("water", "boil"))

    def find(query):
        assert query == "water boil"
        return ["/content/zim_a/Water", "/content/zim_a/Other"]

    result = measure_keywords("m", questions, make=make, find=find)

    assert [(r.question, r.valid, r.found) for r in result.rows] == [("q01", True, True), ("q02", False, None)]  # q03 has no article source
    assert result.valid_rate == 0.5 and result.found_rate == 1.0


def test_a_search_that_misses_the_article_is_a_miss():
    result = measure_keywords("m", [question("q01", ARTICLE)], make=lambda m, t: Keywords(("x",)), find=lambda q: ["/content/zim_a/Other"])

    assert result.rows[0].found is False and result.found_rate == 0.0


def test_a_link_with_percent_encoding_still_matches():
    article = SourceRef("article", (1,), zim="zim_a", path="Café")

    result = measure_keywords("m", [question("q01", article)], make=lambda m, t: Keywords(("x",)), find=lambda q: ["/content/zim_a/Caf%C3%A9"])

    assert result.rows[0].found is True


def test_results_are_merged_by_model_and_saved_as_json_and_a_report(tmp_path):
    speed = measure_speed("m:1", [("q01", [])], generate=lambda m, x: generation(1000, 10.0, 11, 11.0), warm=lambda model: 2.0, unload=lambda model: None, info=lambda model: None)
    words = measure_keywords("m:1", [question("q01", ARTICLE)], make=lambda m, t: Keywords(("x",)), find=lambda q: ["/content/zim_a/Water"])

    save_results(tmp_path, speed=speed, keywords=words)
    other = measure_speed("m:2", [("q01", [])], generate=lambda m, x: generation(1000, 20.0, 11, 21.0), warm=lambda model: 3.0, unload=lambda model: None, info=lambda model: None)
    save_results(tmp_path, speed=other)

    saved = json.loads((tmp_path / "models.json").read_text(encoding="utf-8"))
    assert sorted(saved["models"]) == ["m:1", "m:2"]  # the second save kept the first
    assert saved["models"]["m:1"]["keywords"]["found_rate"] == 1.0
    text = (tmp_path / "report.md").read_text(encoding="utf-8")
    assert "m:1" in text and "m:2" in text and "50.0" in text  # 1000 tokens in 20 s


def test_the_report_says_what_failed():
    failed = measure_speed("x", [("q01", [])], generate=lambda m, x: (_ for _ in ()).throw(LLMError("boom")), warm=lambda model: 1.0, unload=lambda model: None, info=lambda model: None)

    lines = report_lines({"x": {"speed": failed.as_dict(), "keywords": None}})

    assert any("boom" in line for line in lines)


def test_keywords_row_is_plain_data():
    assert KeywordsRow("q01", True, 1.5, "a b", True).seconds == 1.5


# --- the command and the settings ---------------------------------------------------------------


def write_baseline_and_question(tmp_path):
    from pathlib import Path

    Path("evals/questions").mkdir(parents=True)
    Path("evals/questions/q01-water.toml").write_text(
        'id = "q01"\nquestion = "Why does water boil?"\nlanguage = "en"\ntype = "one_source"\nkey_facts = ["a"]\n'
        '[[sources]]\nkind = "article"\nzim = "zim_a"\npath = "Water"\nfacts = [1]\n',
        encoding="utf-8",
    )
    Path("evals/baseline").mkdir(parents=True)
    Path("evals/baseline/answers.jsonl").write_text(json.dumps(record("q01", 3000)) + "\n", encoding="utf-8")


def test_the_models_command_measures_each_model_and_saves_the_results(tmp_path, capsys, fake_ollama, monkeypatch):
    from conftest import chat_chunk, usage_chunk

    from knowledge_assistant.cli import main

    write_baseline_and_question(tmp_path)
    server = fake_ollama(
        chunks=[chat_chunk("Water boils."), chat_chunk(" Yes."), usage_chunk(3000, 5)],
        loaded=[{"name": "m:1", "size": 18_000_000_000, "size_vram": 18_000_000_000, "context_length": 32768, "runner": "mlx"}],
    )
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", server.base_url)

    assert main(["eval", "models", "--models", "m:1", "--prompts", "1", "--no-keywords"]) == 0

    saved = json.loads((tmp_path / "evals/models/models.json").read_text(encoding="utf-8"))
    speed = saved["models"]["m:1"]["speed"]
    assert (speed["runner"], speed["memory_gb"]) == ("mlx", 18.0)
    assert speed["load_seconds"] is not None
    assert speed["rows"][0]["prompt_tokens"] == 3000
    chats = [r for r in server.requests if "messages" in r]
    assert chats[0]["model"] == "m:1" and chats[0]["reasoning_effort"] == "none"  # the prefill is measured alone
    assert "m:1" in capsys.readouterr().out


def test_a_model_that_is_not_installed_fails_the_command_but_is_saved(tmp_path, fake_ollama, monkeypatch):
    from knowledge_assistant.cli import main

    write_baseline_and_question(tmp_path)
    server = fake_ollama(chat_status=404, chat_error="model 'm:1' not found")
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", server.base_url)

    assert main(["eval", "models", "--models", "m:1", "--no-keywords"]) == 1

    saved = json.loads((tmp_path / "evals/models/models.json").read_text(encoding="utf-8"))
    assert "not installed" in saved["models"]["m:1"]["speed"]["error"]


def test_the_keywords_command_uses_the_keywords_model_when_one_is_set(capsys, monkeypatch, fake_ollama):
    from knowledge_assistant.cli import main

    server = fake_ollama(replies=['{"keywords": ["water", "boiling"]}'])
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", server.base_url)
    monkeypatch.setenv("KA_OLLAMA__ANSWER_MODEL", "big:27b")
    monkeypatch.setenv("KA_OLLAMA__KEYWORDS_MODEL", "small:4b")

    assert main(["keywords", "Why does water boil?"]) == 0

    assert server.requests[0]["model"] == "small:4b" and "small:4b" in capsys.readouterr().err


def test_without_a_keywords_model_the_answer_model_makes_the_keywords(monkeypatch, fake_ollama):
    from knowledge_assistant.cli import main

    server = fake_ollama(replies=['{"keywords": ["water"]}'])
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", server.base_url)
    monkeypatch.setenv("KA_OLLAMA__ANSWER_MODEL", "big:27b")

    assert main(["keywords", "Why does water boil?"]) == 0

    assert server.requests[0]["model"] == "big:27b"


def test_a_run_records_the_model_that_made_the_keywords(tmp_path):
    from knowledge_assistant.config import Settings
    from knowledge_assistant.evals.session import new_run

    same = new_run(Settings(), tmp_path / "a", mode="rag", thinking=None, top=8)
    other = new_run(Settings(ollama={"keywords_model": "small:4b"}), tmp_path / "b", mode="rag", thinking=None, top=8)

    assert same["keywords_model"] == "ornith:35b" and other["keywords_model"] == "small:4b"
