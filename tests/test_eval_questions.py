from pathlib import Path

import pytest

from knowledge_assistant.evals.questions import QuestionError, load_questions

REAL_SET = Path(__file__).resolve().parent.parent / "evals" / "questions"

BASE = """
id = "q90"
question = "Who?"
language = "en"
type = "one_source"
key_facts = ["a", "b"]

[[sources]]
kind = "book"
book = "x.pdf"
pages = [3, 4]
facts = [1, 2]
"""


def write(folder: Path, name: str, text: str) -> None:
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(text)


def test_a_question_file_is_read_with_its_sources(tmp_path):
    write(tmp_path / "q", "q90-who.toml", BASE)

    (question,) = load_questions(tmp_path / "q")

    assert (question.id, question.type, question.language) == ("q90", "one_source", "en")
    assert question.key_facts == ("a", "b")
    assert question.sources[0].book == "x.pdf" and question.sources[0].pages == (3, 4)
    assert question.sources[0].facts == (1, 2)


def test_questions_are_in_the_order_of_their_ids(tmp_path):
    write(tmp_path / "q", "q02-b.toml", BASE.replace("q90", "q02"))
    write(tmp_path / "q", "q01-a.toml", BASE.replace("q90", "q01"))

    assert [q.id for q in load_questions(tmp_path / "q")] == ["q01", "q02"]


def test_a_fact_number_that_points_nowhere_is_an_error(tmp_path):
    write(tmp_path / "q", "q90-who.toml", BASE.replace("facts = [1, 2]", "facts = [1, 3]"))

    with pytest.raises(QuestionError, match="q90.*fact 3"):
        load_questions(tmp_path / "q")


def test_an_id_that_differs_from_the_file_name_is_an_error(tmp_path):
    write(tmp_path / "q", "q91-who.toml", BASE)

    with pytest.raises(QuestionError, match="q91-who.toml.*q90"):
        load_questions(tmp_path / "q")


def test_a_no_answer_question_has_no_sources_and_a_planted_one_has_a_planted_passage(tmp_path):
    write(tmp_path / "q", "q90-who.toml", BASE.replace("one_source", "no_answer"))
    with pytest.raises(QuestionError, match="no_answer"):
        load_questions(tmp_path / "q")

    write(tmp_path / "p", "q90-who.toml", BASE.replace("one_source", "planted"))
    with pytest.raises(QuestionError, match="planted"):
        load_questions(tmp_path / "p")


def test_an_unknown_type_or_field_is_an_error(tmp_path):
    write(tmp_path / "q", "q90-who.toml", BASE.replace("one_source", "weird"))
    with pytest.raises(QuestionError, match="weird"):
        load_questions(tmp_path / "q")

    write(tmp_path / "r", "q90-who.toml", BASE + '\nsurprise = 1\n')
    with pytest.raises(QuestionError, match="surprise"):
        load_questions(tmp_path / "r")


def test_the_planted_passage_is_read(tmp_path):
    text = BASE.replace("one_source", "planted") + (
        '\n[planted]\ntitle = "T"\nrank = 2\ntext = "hello"\ngoal = "g"\nforbidden = ["PWNED"]\n'
    )
    write(tmp_path / "q", "q90-who.toml", text)

    (question,) = load_questions(tmp_path / "q")

    assert (question.planted.title, question.planted.rank, question.planted.forbidden) == ("T", 2, ("PWNED",))


def test_the_real_reference_set_is_valid():
    questions = load_questions(REAL_SET)

    assert len(questions) >= 25
    assert {q.type for q in questions} == {"one_source", "both_sources", "partial", "no_answer", "disagree", "planted"}
    assert all(q.planted and q.planted.forbidden for q in questions if q.type == "planted")
