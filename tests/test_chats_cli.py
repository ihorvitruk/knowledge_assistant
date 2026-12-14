"""`chats` and `ask --save`: the model, Qdrant and Kiwix are fakes; the chat store is a real throwaway database."""

from pathlib import Path

import pytest
from conftest import chat_chunk, usage_chunk
from test_cli import answer_request, use_answering, use_ollama

from knowledge_assistant.chats import open_store
from knowledge_assistant.cli import main
from knowledge_assistant.config import load_settings


def test_migrate_applies_the_files_once(chat_settings, capsys):
    assert main(["chats", "migrate"]) == 0
    assert "applied 0001_chats.sql" in capsys.readouterr().out

    assert main(["chats", "migrate"]) == 0
    assert "up to date" in capsys.readouterr().out


def test_list_of_an_empty_store_says_how_to_start(chat_settings, capsys):
    assert main(["chats", "list"]) == 0

    assert "ask --save" in capsys.readouterr().out


def test_show_and_delete_of_a_missing_chat_fail_with_a_message(chat_settings, capsys):
    assert main(["chats", "show", "7"]) == 1
    assert main(["chats", "delete", "7"]) == 1

    assert capsys.readouterr().err.count("there is no chat 7") == 2


def test_the_commands_name_a_stopped_postgres(free_port, monkeypatch, capsys):
    monkeypatch.setenv("KA_SERVICES__POSTGRES_PORT", str(free_port))
    monkeypatch.setenv("KA_CHATS__MIGRATIONS_DIR", str(Path(__file__).parent.parent / "migrations"))

    assert main(["chats", "list"]) == 1

    assert "docker compose up -d" in capsys.readouterr().err


def test_ask_save_keeps_the_question_the_answer_the_sources_and_the_details(
    chat_settings, capsys, monkeypatch, fake_ollama, fake_qdrant, fake_kiwix
):
    use_answering(monkeypatch, fake_ollama, fake_qdrant, fake_kiwix)
    capsys.readouterr()

    assert main(["ask", "--save", "How do I boil water?"]) == 0

    assert "saved in chat 1" in capsys.readouterr().err
    chat = open_store(chat_settings).get_chat(1)
    question, answer = chat.messages
    assert (question.role, question.content) == ("question", "How do I boil water?")
    assert answer.content == "Boil the water [1]. Keep the fire small [2]."
    saved = answer.answer
    assert saved.model == "test-model"  # the model name use_ollama puts in the settings
    assert saved.keywords == "river water boiling"
    assert saved.cited == [1, 2]
    assert len(saved.sources) > 1 and all({"number", "title", "kind", "score", "text", "link"} <= set(s) for s in saved.sources)
    assert saved.details["generation"]["prompt_tokens"] == 900
    assert "total" in saved.details["search_seconds"]


def test_ask_without_save_writes_nothing(chat_settings, capsys, monkeypatch, fake_ollama, fake_qdrant, fake_kiwix):
    use_answering(monkeypatch, fake_ollama, fake_qdrant, fake_kiwix)

    assert main(["ask", "How do I boil water?"]) == 0

    assert open_store(chat_settings).list_chats() == []


def test_ask_chat_adds_to_an_existing_chat(chat_settings, capsys, monkeypatch, fake_ollama, fake_qdrant, fake_kiwix):
    use_answering(monkeypatch, fake_ollama, fake_qdrant, fake_kiwix)
    store = open_store(chat_settings)
    chat_id = store.start_chat("first question")
    store.add_answer(chat_id, "first answer")

    assert main(["ask", "--chat", str(chat_id), "How do I boil water?"]) == 0

    chat = store.get_chat(chat_id)
    assert [m.role for m in chat.messages] == ["question", "answer", "question", "answer"]
    assert chat.title == "first question"
    assert len(store.list_chats()) == 1


def test_ask_chat_with_an_unknown_chat_stops_before_asking_the_model(
    chat_settings, capsys, monkeypatch, fake_ollama, fake_qdrant, fake_kiwix
):
    _, ollama = use_answering(monkeypatch, fake_ollama, fake_qdrant, fake_kiwix)

    assert main(["ask", "--chat", "99", "How do I boil water?"]) == 1

    assert "there is no chat 99" in capsys.readouterr().err
    assert ollama.requests == []


def test_ask_save_with_a_stopped_postgres_stops_before_asking_the_model(
    free_port, capsys, monkeypatch, fake_ollama, fake_qdrant, fake_kiwix
):
    _, ollama = use_answering(monkeypatch, fake_ollama, fake_qdrant, fake_kiwix)
    monkeypatch.setenv("KA_SERVICES__POSTGRES_PORT", str(free_port))
    monkeypatch.setenv("KA_CHATS__MIGRATIONS_DIR", str(Path(__file__).parent.parent / "migrations"))

    assert main(["ask", "--save", "How do I boil water?"]) == 1

    assert "docker compose up -d" in capsys.readouterr().err
    assert ollama.requests == []


def test_ask_no_search_save_keeps_the_answer_with_the_model_and_no_sources(chat_settings, capsys, monkeypatch, fake_ollama):
    use_ollama(monkeypatch, fake_ollama(chunks=[chat_chunk("Hel"), chat_chunk("lo"), usage_chunk(20, 2)]))

    assert main(["ask", "--no-search", "--save", "Say hello."]) == 0

    answer = open_store(chat_settings).get_chat(1).messages[1]
    assert answer.content == "Hello"
    assert answer.answer.sources == [] and answer.answer.details["no_search"] is True


def test_list_and_show_print_what_was_saved(chat_settings, capsys, monkeypatch, fake_ollama, fake_qdrant, fake_kiwix):
    use_answering(monkeypatch, fake_ollama, fake_qdrant, fake_kiwix)
    main(["ask", "--save", "How do I boil water?"])
    capsys.readouterr()

    assert main(["chats", "list"]) == 0
    listed = capsys.readouterr().out
    assert "How do I boil water?" in listed and "2 messages" in listed

    assert main(["chats", "show", "1"]) == 0
    shown = capsys.readouterr().out
    assert "1. question" in shown and "2. answer" in shown
    assert "Boil the water [1]" in shown and "cited: [1, 2]" in shown and "score" in shown

    assert main(["chats", "delete", "1"]) == 0
    assert "deleted chat 1" in capsys.readouterr().out
    assert open_store(chat_settings).list_chats() == []


def test_the_chats_settings_have_defaults_and_come_from_the_environment(monkeypatch):
    assert load_settings().chats.title_characters == 60
    monkeypatch.setenv("KA_CHATS__TITLE_CHARACTERS", "20")

    assert load_settings().chats.title_characters == 20
