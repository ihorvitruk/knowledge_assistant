import pytest

from knowledge_assistant.keywords import SYSTEM, Keywords, KeywordsError, make_keywords


def chat_returning(answer):
    asked = []

    def chat(system, user):
        asked.append((system, user))
        return answer

    chat.asked = asked
    return chat


def test_the_question_goes_to_the_model_as_it_was_asked_with_the_instructions():
    chat = chat_returning({"keywords": ["river water purification"]})

    make_keywords("  How do I make river water safe?  ", chat)

    assert chat.asked == [(SYSTEM, "How do I make river water safe?")]


def test_the_keywords_are_returned_in_order_and_joined_for_the_search():
    found = make_keywords("q", chat_returning({"keywords": ["river water purification", "boiling"]}))

    assert found == Keywords(("river water purification", "boiling"))
    assert found.query == "river water purification boiling"


def test_keywords_are_trimmed_and_a_repeat_is_dropped_whatever_its_case():
    found = make_keywords("q", chat_returning({"keywords": [" Water ", "water", "Boiling", "", "  "]}))

    assert found.words == ("Water", "Boiling")


def test_something_that_is_not_text_is_dropped():
    found = make_keywords("q", chat_returning({"keywords": ["water", 7, None, ["x"], "fire"]}))

    assert found.words == ("water", "fire")


def test_no_more_than_eight_keywords_are_kept():
    found = make_keywords("q", chat_returning({"keywords": [f"word{i}" for i in range(20)]}))

    assert found.words == tuple(f"word{i}" for i in range(8))


def test_one_string_is_taken_as_one_keyword():
    assert make_keywords("q", chat_returning({"keywords": "river water"})).words == ("river water",)


@pytest.mark.parametrize(
    "answer",
    [{}, {"keywords": []}, {"keywords": ["", " "]}, {"keywords": None}, {"keywords": 5}, {"words": ["water"]}],
)
def test_an_answer_with_no_usable_keywords_is_an_error(answer):
    with pytest.raises(KeywordsError, match="keywords"):
        make_keywords("q", chat_returning(answer))


def test_an_empty_question_is_refused_before_the_model_is_asked():
    chat = chat_returning({"keywords": ["x"]})

    with pytest.raises(ValueError, match="question"):
        make_keywords("   ", chat)

    assert chat.asked == []


def test_the_instructions_say_what_the_model_must_do():
    for needed in ("English Wikipedia", "JSON", "keywords", "any language"):
        assert needed in SYSTEM


def test_the_instructions_are_in_english_only():
    assert SYSTEM.isascii()
