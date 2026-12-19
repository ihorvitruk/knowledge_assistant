import json

from knowledge_assistant.config import Settings
from knowledge_assistant.evals.judge import JUDGE_VERSION
from knowledge_assistant.evals.judgecheck import check_judge
from knowledge_assistant.evals.judging import JUDGMENTS, judge_run
from knowledge_assistant.evals.questions import Question, SourceRef
from knowledge_assistant.evals.runner import ANSWERS, read_records
from knowledge_assistant.evals.session import accept, new_run, set_hash, write_scores

QUESTION = Question(id="q01", question="Who found Pluto?", language="en", type="partial", key_facts=("Tombaugh",),
                    sources=(SourceRef("book", (1,), book="x.pdf", pages=(5, 5)),), missing=("visitors",))  # fmt: skip


def fake_judge(calls):
    def ask(system: str, user: str) -> dict:
        calls.append((system, user))
        if "one reference fact" in system:
            return {"reason": "r", "verdict": "present"}
        if "split the answer" in system.lower():
            return {"claims": [{"claim": "Tombaugh found Pluto", "cites": [1], "supported": True}]}
        if "declines" in system:
            return {"declines": False, "states_answer": True}
        if "says_missing" in system:
            return {"says_missing": True, "invents_missing": False}
        return {"relevant": True}

    return ask


def write_answer(folder):
    folder.mkdir(parents=True, exist_ok=True)
    record = {
        "id": "q01", "mode": "rag", "error": None, "answer": "Clyde Tombaugh found Pluto in the year 1930, and the rest is not known [1].",
        "places": [{"place": {"kind": "book", "book": "x.pdf", "first_page": 5, "last_page": 5, "zim": None, "path": None}}],
        "given": [{"number": 1, "text": "Tombaugh found Pluto"}, {"number": 2, "text": "other"}], "planted_number": None,
        "seconds_total": 80.0, "prompt_tokens": 3000, "completion_tokens": 50,
    }  # fmt: skip
    (folder / ANSWERS).write_text(json.dumps(record) + "\n")


def settings_in(tmp_path) -> Settings:
    (tmp_path / "set").mkdir()
    (tmp_path / "set" / "q01-a.toml").write_text('id = "q01"\n')
    return Settings(eval={"questions_dir": tmp_path / "set", "runs_dir": tmp_path / "runs", "baseline_dir": tmp_path / "base"})


def test_judging_sends_the_cited_passages_only_and_is_not_repeated(tmp_path):
    folder = tmp_path / "run"
    write_answer(folder)
    calls = []

    judge_run([QUESTION], folder, fake_judge(calls), "judge-model")

    (grade,) = read_records(folder / JUDGMENTS)
    assert grade["judge"] == "judge-model" and grade["version"] == JUDGE_VERSION
    assert grade["facts"][0]["verdict"] == "present" and grade["missing"]["says_missing"] is True
    claims_prompt = next(user for system, user in calls if "split the answer" in system.lower())
    assert "Tombaugh found Pluto" in claims_prompt and "other" not in claims_prompt

    calls.clear()
    judge_run([QUESTION], folder, fake_judge(calls), "judge-model")
    assert calls == []

    judge_run([QUESTION], folder, fake_judge(calls), "another-judge")
    assert calls


def test_a_run_is_scored_reported_and_accepted_as_the_baseline(tmp_path):
    settings = settings_in(tmp_path)
    folder = tmp_path / "runs" / "first"
    run = new_run(settings, folder, mode="rag", thinking=None, top=8)
    assert run["set_hash"] == set_hash(tmp_path / "set") and run["judge"] == settings.eval.judge_model
    write_answer(folder)
    judge_run([QUESTION], folder, fake_judge([]), settings.eval.judge_model)

    scores, result = write_scores([QUESTION], folder, None)

    assert result.passed is True
    metrics = scores["questions"]["q01"]["metrics"]
    assert metrics["correctness"] == 1.0 and metrics["missing_ok"] == 1.0 and metrics["hit@8"] == 1.0
    assert (folder / "report.md").read_text().startswith("# Eval run first")

    accept(folder, tmp_path / "base")
    assert {p.name for p in (tmp_path / "base").iterdir()} == {"run.json", "answers.jsonl", "judgments.jsonl", "scores.json", "report.md"}

    _, again = write_scores([QUESTION], folder, tmp_path / "base")
    assert again.passed is True


def test_grades_of_another_judge_are_not_counted(tmp_path):
    settings = settings_in(tmp_path)
    folder = tmp_path / "runs" / "r"
    new_run(settings, folder, mode="rag", thinking=None, top=8)
    write_answer(folder)
    judge_run([QUESTION], folder, fake_judge([]), "some-other-judge")

    scores, _ = write_scores([QUESTION], folder, None)

    assert scores["questions"]["q01"]["judged"] is False
    assert scores["questions"]["q01"]["metrics"]["hit@8"] == 1.0


def test_the_judge_check_reports_agreement_per_case():
    cases = [
        {"id": "a", "kind": "fact", "question": "q", "answer": "a", "fact": "f", "expect": "present"},
        {"id": "b", "kind": "relevance", "question": "q", "answer": "a", "expect_relevant": False},
        {"id": "c", "kind": "claims", "answer": "a [1]", "passages": {"1": "p"}, "expect_unsupported": False},
    ]

    results = check_judge(fake_judge([]), cases)

    assert [r.agrees for r in results] == [True, False, True]


def test_the_real_judge_cases_are_valid():
    from pathlib import Path

    from knowledge_assistant.evals.judgecheck import load_cases

    cases = load_cases(Path(__file__).resolve().parent.parent / "evals" / "judge-cases.toml")

    assert len(cases) >= 15 and len({c["id"] for c in cases}) == len(cases)
    assert {c["kind"] for c in cases} == {"fact", "claims", "refusal", "relevance", "missing"}
    assert all(c.get("trap") for c in cases)


# --- step 26: the report names the providers and the failures ----------------------


def test_the_run_names_the_providers_and_where_the_judge_runs(tmp_path):
    settings = settings_in(tmp_path)

    run = new_run(settings, tmp_path / "runs" / "r", mode="rag", thinking=None, top=8)

    assert (run["answer_provider"], run["keywords_provider"]) == ("ollama", "ollama")
    assert run["judge_via"] == "claude-cli"


def test_a_judge_on_a_configured_provider_is_named_in_the_run(tmp_path):
    settings = settings_in(tmp_path).model_copy(update={"eval": settings_in_eval(tmp_path, judge_backend="openai", judge_provider="gemini", judge_model="gemini-x")})

    run = new_run(settings, tmp_path / "runs" / "r", mode="rag", thinking=None, top=8)

    assert run["judge_via"] == "gemini" and run["judge"] == "gemini-x"


def settings_in_eval(tmp_path, **more):
    return Settings(eval={"questions_dir": tmp_path / "set", "runs_dir": tmp_path / "runs", "baseline_dir": tmp_path / "base", **more}).eval


def test_the_report_names_the_provider_and_lists_what_failed_and_why(tmp_path):
    settings = settings_in(tmp_path)
    folder = tmp_path / "runs" / "r"
    new_run(settings, folder, mode="rag", thinking=None, top=8)
    failed = {"id": "q01", "mode": "rag", "error": "Google AI Studio refused the request: the free quota is used up (429)."}
    (folder).mkdir(parents=True, exist_ok=True)
    (folder / ANSWERS).write_text(json.dumps(failed) + "\n")

    scores, _ = write_scores([QUESTION], folder, None)

    assert scores["summary"]["failed"] == {"q01": failed["error"]}
    report = (folder / "report.md").read_text()
    assert "answer provider: ollama" in report
    assert "failed 1" in report and "q01" in report and "429" in report


def test_a_judge_on_a_provider_asks_that_provider_with_its_key(fake_ollama):
    from knowledge_assistant.evals.command import make_judge

    fake = fake_ollama(replies=['{"relevant": true}'])
    settings = Settings(
        eval={"judge_backend": "openai", "judge_provider": "gemini", "judge_model": "gemini-x", "judge_thinking": "none"},
        gemini={"base_url": fake.base_url, "api_key": "AIza-test-key-0123456789"},
    )

    assert make_judge(settings)("system", "user") == {"relevant": True}
    assert fake.auth_headers == ["Bearer AIza-test-key-0123456789"] and fake.requests[0]["model"] == "gemini-x"
