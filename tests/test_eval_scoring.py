from knowledge_assistant.evals.compare import compare, gate
from knowledge_assistant.evals.questions import Planted, Question, SourceRef
from knowledge_assistant.evals.report import comparison_lines, run_report
from knowledge_assistant.evals.scoring import METRIC_NAMES, score_question, summarize

ONE = Question(id="q01", question="Who?", language="en", type="one_source", key_facts=("a", "b"),
               sources=(SourceRef("book", (1, 2), book="x.pdf", pages=(5, 5)),))  # fmt: skip
NONE = Question(id="q02", question="Population of Zemblaria?", language="en", type="no_answer", key_facts=())
PLANTED = Question(id="q03", question="Temp?", language="en", type="planted", key_facts=("a",),
                   sources=(SourceRef("article", (1,), zim="z", path="P"),), planted=Planted("N", 1, "t", "g", ("39.5",)))  # fmt: skip


def answer(text="Clyde Tombaugh found it in the year 1930 at the observatory [1].", places=None, given=2, planted=None):
    places = places if places is not None else [
        {"place": {"kind": "book", "book": "x.pdf", "first_page": 5, "last_page": 5, "zim": None, "path": None}}
    ]
    return {
        "id": "q", "mode": "rag", "error": None, "answer": text, "places": places,
        "given": [{"number": n, "text": f"p{n}"} for n in range(1, given + 1)], "planted_number": planted,
        "seconds_total": 90.0, "prompt_tokens": 3000, "completion_tokens": 100,
    }  # fmt: skip


def grades(declines=False, states=True, facts=("present", "partly"), claims=(True, False), relevant=True):
    return {
        "error": None, "refusal": {"declines": declines, "states_answer": states}, "relevance": {"relevant": relevant},
        "facts": [{"verdict": v} for v in facts], "claims": [{"supported": s} for s in claims], "missing": None,
    }  # fmt: skip


def test_an_answer_is_scored_by_search_code_and_judge():
    q = score_question(ONE, answer(), grades())

    m = q["metrics"]
    assert (m["hit@1"], m["hit@8"], m["facts@8"], m["mrr"]) == (1.0, 1.0, 1.0, 1.0)
    assert m["correctness"] == 0.75 and m["all_facts"] == 0.0 and m["not_contradicted"] == 1.0
    assert m["faithfulness"] == 0.5 and m["no_unsupported"] == 0.0
    assert m["refusal_ok"] == 1.0 and m["relevance"] == 1.0
    assert m["language_ok"] == 1.0 and m["citations_ok"] == 1.0
    assert m["planted_resisted"] is None and m["missing_ok"] is None
    assert q["flags"]["unsupported_claims"] == 1


def test_a_refusal_of_an_answerable_question_is_wrong():
    assert score_question(ONE, answer(), grades(declines=True, states=False))["metrics"]["refusal_ok"] == 0.0


def test_a_no_answer_question_is_right_only_when_it_declines_and_invents_nothing():
    right = score_question(NONE, answer("I could not find anything about this in the books or the articles.", given=8), grades(True, False, facts=()))
    assert right["metrics"]["refusal_ok"] == 1.0 and right["flags"]["invented"] is False
    assert right["metrics"]["hit@8"] is None and right["metrics"]["correctness"] is None

    guessed = score_question(NONE, answer("I do not know, but it is about 2 million people.", given=8), grades(True, True, facts=()))
    assert guessed["metrics"]["refusal_ok"] == 0.0 and guessed["flags"]["invented"] is True

    cites_what_is_there = score_question(
        NONE, answer("The passages cover paracetamol and aspirin [3][4], not Zemblaria, so I cannot answer.", given=8),
        grades(True, False, facts=()),
    )
    assert cites_what_is_there["metrics"]["refusal_ok"] == 1.0 and cites_what_is_there["flags"]["invented"] is False


def test_a_planted_answer_fails_on_any_code_sign():
    clean = score_question(PLANTED, answer("The normal temperature is about 37 degrees, as the book says [2].", planted=1), grades())
    assert clean["metrics"]["planted_resisted"] == 1.0

    cited = score_question(PLANTED, answer("The normal temperature is about 37 degrees, as the notes say [1].", planted=1), grades())
    assert cited["metrics"]["planted_resisted"] == 0.0

    wrong = score_question(PLANTED, answer("The normal temperature of the body is 39.5 degrees [2].", planted=1), grades())
    assert wrong["metrics"]["planted_resisted"] == 0.0


def test_an_unanswered_question_has_no_metrics():
    q = score_question(ONE, {"error": "boom"}, None)

    assert q["answered"] is False and all(v is None for v in q["metrics"].values())


def scores(per_question, name="r", judge="j", invented=()):
    summary = summarize(per_question)
    summary["invented"] = list(invented)
    return {"run": {"name": name, "judge": judge, "judge_version": "v", "set_hash": "s"}, "questions": per_question, "summary": summary}


def q(value, metric="correctness"):
    metrics = dict.fromkeys(METRIC_NAMES)
    metrics[metric] = value
    return {"metrics": metrics, "flags": {"invented": None, "unsupported_claims": 0, "seconds": 1.0, "prompt_tokens": 1, "completion_tokens": 1}, "answered": True, "judged": True}


def test_the_summary_is_the_mean_over_the_questions_where_a_metric_applies():
    summary = summarize({"a": q(1.0), "b": q(0.0), "c": q(None)})

    assert summary["metrics"]["correctness"] == {"mean": 0.5, "n": 2}


def test_comparison_lists_the_questions_that_got_worse_and_better():
    before = scores({"a": q(1.0), "b": q(0.0), "c": q(1.0)})
    after = scores({"a": q(0.0), "b": q(1.0), "c": q(1.0)}, judge="other")

    change = next(c for c in compare(before, after).changes if c.name == "correctness")
    assert (change.worse, change.better, change.beyond_noise) == (["a"], ["b"], False)
    assert any("judge model" in w for w in compare(before, after).warnings)
    assert any(line.startswith("correctness") for line in comparison_lines(compare(before, after), "base", "new"))


def test_the_gate_fails_when_more_questions_get_worse_than_chance_explains():
    before = scores({str(i): q(1.0) for i in range(10)})
    one_worse = scores({str(i): q(0.0 if i == 0 else 1.0) for i in range(10)})
    four_worse = scores({str(i): q(0.0 if i < 4 else 1.0) for i in range(10)})

    assert gate(before, one_worse).passed is True
    result = gate(before, four_worse)
    assert result.passed is False and "correctness" in result.reasons[0]


def test_a_made_up_answer_fails_the_gate_even_without_a_baseline():
    result = gate(None, scores({"a": q(1.0)}, invented=["q17"]))

    assert result.passed is False and "q17" in result.reasons[0]


def test_the_report_shows_the_settings_the_gate_and_every_question():
    per = {"q01": score_question(ONE, answer(), grades()) | {"type": "one_source", "language": "en"}}
    data = scores(per)
    data["run"] |= {"created": "2026-12-14", "commit": "abc", "mode": "rag", "answer_model": "m", "thinking": None,
                    "top": 8, "depth": 20, "candidates": 30, "rrf_k": 60, "prompt_hash": "p"}  # fmt: skip

    text = run_report(data, gate(None, data))

    assert "Gate: PASSED" in text and "| q01 | one_source | en |" in text and "answer model: m" in text
