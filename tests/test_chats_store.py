"""The chat store. The title and the details are plain code; the rest runs on a real throwaway Postgres database."""

from dataclasses import replace
from pathlib import Path

import psycopg
import pytest

from knowledge_assistant.chats import AnswerDetails, ChatStore, ChatStoreError, open_store
from knowledge_assistant.chats.store import conninfo, title_from
from knowledge_assistant.config import ServicesSettings, load_settings

DETAILS = AnswerDetails(
    model="ornith:35b",
    keywords="river water boil",
    cited=[1, 3],
    sources=[
        {"number": 1, "kind": "books", "title": "A Book", "score": 0.91, "text": "Boil it for one minute."},
        {"number": 2, "kind": "wiki", "title": "Water", "score": 0.40, "text": "Water boils at 100 °C."},
    ],
    details={"books_candidates": 30, "search_seconds": {"total": 5.5}, "notes": []},
)


# --- the title, no database ---------------------------------------------------


def test_a_short_question_is_its_own_title():
    assert title_from("How do I boil water?", 60) == "How do I boil water?"


def test_a_long_question_is_cut_with_dots_at_the_limit():
    title = title_from("word " * 40, 30)

    assert len(title) <= 30 and title.endswith("...")


def test_the_title_is_one_line():
    assert title_from("  two\n\nlines\tof   text ", 60) == "two lines of text"


def test_the_address_of_the_database_comes_from_the_settings():
    address = conninfo(ServicesSettings(postgres_port=5999), "other")

    assert "port=5999" in address and "dbname=other" in address and "user=knowledge_assistant" in address


# --- the store, real database ---------------------------------------------------


def test_a_new_chat_has_its_first_question_as_message_one(chat_store):
    chat_id = chat_store.start_chat("How do I boil water?")

    chat = chat_store.get_chat(chat_id)
    assert chat.title == "How do I boil water?"
    assert [(m.position, m.role, m.content) for m in chat.messages] == [(1, "question", "How do I boil water?")]


def test_an_answer_keeps_its_sources_and_details_exactly(chat_store):
    chat_id = chat_store.start_chat("Q")
    chat_store.add_answer(chat_id, "Boil it [1].", DETAILS)

    question, answer = chat_store.get_chat(chat_id).messages

    assert (answer.position, answer.role, answer.content) == (2, "answer", "Boil it [1].")
    assert answer.answer == DETAILS  # including the degree sign and the nested numbers
    assert question.answer is None


def test_the_trace_id_of_an_answer_is_kept_and_is_none_when_there_was_no_trace(chat_store):
    chat_id = chat_store.start_chat("Q")
    chat_store.add_answer(chat_id, "A [1].", replace(DETAILS, trace_id="0af7651916cd43dd8448eb211c80319c"))
    chat_store.add_question(chat_id, "Q2")
    chat_store.add_answer(chat_id, "B [1].", DETAILS)

    answers = [m.answer for m in chat_store.get_chat(chat_id).messages if m.answer]

    assert [a.trace_id for a in answers] == ["0af7651916cd43dd8448eb211c80319c", None]


def test_an_answer_without_details_is_allowed(chat_store):
    chat_id = chat_store.start_chat("Q")
    chat_store.add_answer(chat_id, "A")

    assert chat_store.get_chat(chat_id).messages[1].answer is None


def test_more_questions_and_answers_follow_in_order(chat_store):
    chat_id = chat_store.start_chat("first")
    chat_store.add_answer(chat_id, "one")
    chat_store.add_question(chat_id, "second")
    chat_store.add_answer(chat_id, "two", DETAILS)

    messages = chat_store.get_chat(chat_id).messages

    assert [(m.position, m.role, m.content) for m in messages] == [
        (1, "question", "first"), (2, "answer", "one"), (3, "question", "second"), (4, "answer", "two"),
    ]  # fmt: skip


def test_the_list_shows_the_chat_used_last_first_with_its_message_count(chat_store):
    old = chat_store.start_chat("old chat")
    new = chat_store.start_chat("new chat")
    chat_store.add_answer(old, "an answer arrives later")  # moves the old chat to the top

    listed = chat_store.list_chats()

    assert [(c.id, c.title, c.messages) for c in listed] == [(old, "old chat", 2), (new, "new chat", 1)]


def test_an_empty_store_lists_nothing(chat_store):
    assert chat_store.list_chats() == []


def test_a_missing_chat_is_none_and_adding_to_it_is_an_error(chat_store):
    assert chat_store.get_chat(404) is None
    with pytest.raises(ChatStoreError, match="no chat 404"):
        chat_store.add_answer(404, "A")


def test_an_empty_question_is_refused(chat_store):
    with pytest.raises(ValueError):
        chat_store.start_chat("   ")


def test_deleting_a_chat_removes_its_messages_and_details(chat_store, chat_settings):
    chat_id = chat_store.start_chat("Q")
    chat_store.add_answer(chat_id, "A", DETAILS)
    keep = chat_store.start_chat("kept")

    assert chat_store.delete_chat(chat_id) is True

    assert [c.id for c in chat_store.list_chats()] == [keep]
    with psycopg.connect(conninfo(chat_settings.services)) as connection:
        assert connection.execute("SELECT count(*) FROM messages").fetchone()[0] == 1
        assert connection.execute("SELECT count(*) FROM answer_details").fetchone()[0] == 0


def test_deleting_a_chat_that_does_not_exist_says_so(chat_store):
    assert chat_store.delete_chat(404) is False


def test_the_database_itself_refuses_a_message_with_another_role(chat_store, chat_settings):
    chat_id = chat_store.start_chat("Q")

    with psycopg.connect(conninfo(chat_settings.services)) as connection:
        with pytest.raises(psycopg.errors.CheckViolation):
            connection.execute("INSERT INTO messages (chat_id, position, role, content) VALUES (%s, 9, 'system', 'x')", (chat_id,))


def test_the_chats_are_still_there_for_a_new_store_object(chat_store, chat_settings):
    chat_id = chat_store.start_chat("survives")
    chat_store.add_answer(chat_id, "A", DETAILS)

    again = open_store(chat_settings)  # what a restart does: connect again and migrate (nothing to apply)

    assert again.get_chat(chat_id).messages[1].answer == DETAILS


def test_writers_to_one_chat_at_once_get_different_positions(chat_store):
    from concurrent.futures import ThreadPoolExecutor

    chat_id = chat_store.start_chat("Q")
    with ThreadPoolExecutor(6) as pool:
        list(pool.map(lambda n: chat_store.add_question(chat_id, f"q{n}"), range(12)))

    positions = [m.position for m in chat_store.get_chat(chat_id).messages]

    assert positions == list(range(1, 14))


def test_a_stopped_postgres_is_named_in_words(free_port, monkeypatch):
    monkeypatch.setenv("KA_SERVICES__POSTGRES_PORT", str(free_port))
    monkeypatch.setenv("KA_CHATS__MIGRATIONS_DIR", str(Path(__file__).parent.parent / "migrations"))

    with pytest.raises(ChatStoreError, match="cannot use the chat store"):
        open_store(load_settings())


def test_opening_the_store_applies_the_migrations_to_an_empty_database(chat_settings):
    store = open_store(chat_settings)

    assert isinstance(store, ChatStore) and store.list_chats() == []


# --- ratings (step 20, stories 5.1 and 5.2) ---------------------------------------------------------


def answered_chat(store, trace_id=None):
    """A chat with one question and one answer that has details; returns (chat id, answer message id)."""
    chat_id = store.start_chat("How do I boil water?")
    message_id = store.add_answer(
        chat_id, "Boil it [1].", AnswerDetails("m", "boil water", [1], [{"number": 1, "title": "Water", "text": "Boil it.", "score": 0.5}], {}, trace_id)
    )
    return chat_id, message_id


def test_a_rating_is_saved_with_the_answer_and_replaced_when_rated_again(chat_store):
    chat_id, answer = answered_chat(chat_store)

    first = chat_store.rate(answer, 1, "  correct  ")
    again = chat_store.rate(answer, -1, "wrong page")

    assert (first.value, first.comment, first.sent_to_trace) == (1, "correct", False)
    assert (again.value, again.comment) == (-1, "wrong page")
    assert again.created_at == first.created_at and again.updated_at >= first.updated_at
    rated = chat_store.get_chat(chat_id).messages[-1].rating
    assert (rated.value, rated.comment) == (-1, "wrong page")


def test_an_unrated_answer_and_a_question_have_no_rating(chat_store):
    chat_id, _ = answered_chat(chat_store)

    assert [m.rating for m in chat_store.get_chat(chat_id).messages] == [None, None]


def test_only_an_answer_can_be_rated_and_only_with_one_or_minus_one(chat_store):
    chat_id, answer = answered_chat(chat_store)
    question = chat_store.get_chat(chat_id).messages[0].id

    assert chat_store.rate(question, 1) is None
    assert chat_store.rate(99999, 1) is None
    with pytest.raises(ValueError, match="1 .* or -1"):
        chat_store.rate(answer, 0)


def test_removing_a_rating_says_whether_there_was_one(chat_store):
    _, answer = answered_chat(chat_store)
    chat_store.rate(answer, 1)

    assert chat_store.unrate(answer) is True
    assert chat_store.unrate(answer) is False


def test_the_sent_flag_is_kept_until_the_rating_changes(chat_store):
    chat_id, answer = answered_chat(chat_store, trace_id="a" * 32)
    chat_store.rate(answer, 1)

    chat_store.mark_sent_to_trace(answer)
    assert chat_store.get_chat(chat_id).messages[-1].rating.sent_to_trace is True

    chat_store.rate(answer, -1, "changed my mind")
    assert chat_store.get_chat(chat_id).messages[-1].rating.sent_to_trace is False
    assert chat_store.get_answer_trace_id(answer) == "a" * 32


def test_deleting_the_chat_deletes_its_ratings(chat_store):
    chat_id, answer = answered_chat(chat_store)
    chat_store.rate(answer, 1)

    chat_store.delete_chat(chat_id)

    assert chat_store.rated_answers() == []


def test_rated_answers_come_with_their_question_and_can_be_filtered(chat_store):
    _, first = answered_chat(chat_store)
    second_chat = chat_store.start_chat("Why is the sky blue?")
    second = chat_store.add_answer(second_chat, "Scattering.")  # no details
    chat_store.rate(first, 1, "good")
    chat_store.rate(second, -1, "no sources")

    everything = chat_store.rated_answers()
    down = chat_store.rated_answers(-1)

    assert [(r.question, r.rating.value) for r in everything] == [("How do I boil water?", 1), ("Why is the sky blue?", -1)]
    assert [r.message_id for r in down] == [second] and down[0].details is None
    assert everything[0].details.model == "m"
