"""Ratings (step 20): the score on the trace, the API routes, and the `ratings` commands.

Langfuse is a tiny fake HTTP server that remembers what it was sent; the chat store is a real throwaway Postgres
database (these tests are skipped when Postgres is down, like the other store tests).
"""

import base64
import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from fastapi.testclient import TestClient

from knowledge_assistant import scores
from knowledge_assistant.api import create_app
from knowledge_assistant.chats import AnswerDetails
from knowledge_assistant.cli import main
from knowledge_assistant.config import load_settings

TRACE = "b" * 32
SOURCES = [
    {"number": 1, "kind": "books", "title": "Water Handbook", "author": "Jane Author", "where": "p. 12", "link": "water.pdf", "text": "Boil it.", "score": 0.9},
    {"number": 2, "kind": "wiki", "title": "Water", "author": None, "where": "Wikipedia", "link": "http://k/Water", "text": "Water boils.", "score": 0.5},
]


class FakeLangfuse:
    """Records the scores API calls: `calls` is a list of (method, path, headers, body)."""

    def __init__(self, status: int = 200):
        self.status = status
        self.calls: list[tuple[str, str, dict, dict | None]] = []
        self.url = ""


@pytest.fixture
def langfuse():
    servers: list[ThreadingHTTPServer] = []

    def start(status: int = 200) -> FakeLangfuse:
        fake = FakeLangfuse(status)

        class Handler(BaseHTTPRequestHandler):
            def _handle(self):
                size = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(size)) if size else None
                fake.calls.append((self.command, self.path, dict(self.headers), body))
                data = b'{"id": "x"}'
                self.send_response(fake.status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            do_POST = do_DELETE = _handle

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        servers.append(server)
        fake.url = f"http://127.0.0.1:{server.server_port}"
        return fake

    yield start
    for server in servers:
        server.shutdown()


def tracing_on(monkeypatch, url: str):
    monkeypatch.setenv("KA_TRACING__ENABLED", "true")
    monkeypatch.setenv("KA_TRACING__URL", url)
    return load_settings()


# --- the score on the trace ----------------------------------------------------------


def test_a_thumbs_up_becomes_a_true_boolean_score_on_the_trace_with_the_comment(langfuse, monkeypatch):
    fake = langfuse()
    settings = tracing_on(monkeypatch, fake.url)

    assert scores.send_rating(settings, 7, TRACE, 1, "right and cited") is True

    method, path, headers, body = fake.calls[0]
    assert (method, path) == ("POST", "/api/public/scores")
    assert body == {"id": "rating-7", "traceId": TRACE, "name": "user-rating", "dataType": "BOOLEAN", "value": 1, "environment": "chat", "comment": "right and cited"}
    assert headers["Authorization"] == "Basic " + base64.b64encode(b"pk-lf-local:sk-lf-local").decode()


def test_a_thumbs_down_is_false_and_an_empty_comment_is_left_out(langfuse, monkeypatch):
    fake = langfuse()
    settings = tracing_on(monkeypatch, fake.url)

    scores.send_rating(settings, 7, TRACE, -1, "")

    assert fake.calls[0][3]["value"] == 0 and "comment" not in fake.calls[0][3]


def test_a_removed_rating_deletes_its_score(langfuse, monkeypatch):
    fake = langfuse()
    settings = tracing_on(monkeypatch, fake.url)

    assert scores.remove_rating(settings, 7, TRACE) is True

    assert [(c[0], c[1]) for c in fake.calls] == [("DELETE", "/api/public/scores/rating-7")]


def test_nothing_is_sent_when_tracing_is_off_or_the_answer_has_no_trace(langfuse, monkeypatch):
    fake = langfuse()
    on = tracing_on(monkeypatch, fake.url)
    monkeypatch.setenv("KA_TRACING__ENABLED", "false")
    off = load_settings()

    assert scores.send_rating(off, 7, TRACE, 1, "") is False
    assert scores.send_rating(on, 7, None, 1, "") is False
    assert scores.remove_rating(off, 7, TRACE) is False
    assert fake.calls == []


def test_a_langfuse_that_is_down_or_refuses_is_a_false_never_an_error(langfuse, monkeypatch, free_port):
    refusing = langfuse(status=401)
    assert scores.send_rating(tracing_on(monkeypatch, refusing.url), 7, TRACE, 1, "") is False

    assert scores.send_rating(tracing_on(monkeypatch, f"http://127.0.0.1:{free_port}"), 7, TRACE, 1, "") is False
    assert scores.remove_rating(tracing_on(monkeypatch, f"http://127.0.0.1:{free_port}"), 7, TRACE) is False


# --- the API routes -----------------------------------------------------------------


@pytest.fixture
def rated_api(chat_settings, chat_store, langfuse, monkeypatch):
    """(client, store, fake Langfuse, answer id of a traced answer, answer id of an untraced one)."""
    fake = langfuse()
    settings = tracing_on(monkeypatch, fake.url)
    chat_id = chat_store.start_chat("How do I boil water?")
    traced = chat_store.add_answer(chat_id, "Boil it [1].", AnswerDetails("m", "boil water", [1], SOURCES, {}, TRACE))
    chat_store.add_question(chat_id, "And salt?")
    plain = chat_store.add_answer(chat_id, "No idea.", AnswerDetails("m"))
    client = TestClient(create_app(settings, lambda *a: None, chat_store))
    return client, chat_store, fake, traced, plain


def test_rating_an_answer_saves_it_sends_the_score_and_shows_it_in_the_chat(rated_api):
    client, store, fake, traced, _ = rated_api

    reply = client.put(f"/api/messages/{traced}/rating", json={"value": "down", "comment": "page is wrong"})

    assert reply.status_code == 200
    assert (reply.json()["value"], reply.json()["comment"], reply.json()["sent_to_trace"]) == ("down", "page is wrong", True)
    assert fake.calls[0][3]["traceId"] == TRACE and fake.calls[0][3]["value"] == 0
    shown = client.get("/api/chats/1").json()["messages"]
    assert shown[1]["rating"]["value"] == "down" and shown[1]["rating"]["sent_to_trace"] is True
    assert shown[0]["rating"] is None and shown[3]["rating"] is None


def test_changing_a_rating_sends_the_same_score_id_again(rated_api):
    client, _, fake, traced, _ = rated_api

    client.put(f"/api/messages/{traced}/rating", json={"value": "down", "comment": "wrong"})
    client.put(f"/api/messages/{traced}/rating", json={"value": "up"})

    assert [c[3]["id"] for c in fake.calls] == [f"rating-{traced}"] * 2
    assert [c[3]["value"] for c in fake.calls] == [0, 1]


def test_an_answer_without_a_trace_is_rated_but_not_sent(rated_api):
    client, _, fake, _, plain = rated_api

    reply = client.put(f"/api/messages/{plain}/rating", json={"value": "up"})

    assert reply.status_code == 200 and reply.json()["sent_to_trace"] is False
    assert fake.calls == []


def test_the_rating_is_saved_when_langfuse_is_down(chat_settings, chat_store, monkeypatch, free_port):
    settings = tracing_on(monkeypatch, f"http://127.0.0.1:{free_port}")
    chat_id = chat_store.start_chat("Q?")
    answer = chat_store.add_answer(chat_id, "A.", AnswerDetails("m", trace_id=TRACE))
    client = TestClient(create_app(settings, lambda *a: None, chat_store))

    reply = client.put(f"/api/messages/{answer}/rating", json={"value": "up", "comment": "ok"})

    assert reply.status_code == 200 and reply.json()["sent_to_trace"] is False
    assert chat_store.get_chat(chat_id).messages[-1].rating.comment == "ok"


def test_removing_a_rating_deletes_the_score_and_the_next_removal_is_a_404(rated_api):
    client, _, fake, traced, _ = rated_api
    client.put(f"/api/messages/{traced}/rating", json={"value": "up"})

    assert client.delete(f"/api/messages/{traced}/rating").status_code == 204
    assert client.get("/api/chats/1").json()["messages"][1]["rating"] is None
    assert [(c[0], c[1]) for c in fake.calls][-1] == ("DELETE", f"/api/public/scores/rating-{traced}")
    assert client.delete(f"/api/messages/{traced}/rating").status_code == 404


def test_a_question_or_a_missing_message_cannot_be_rated_and_a_bad_rating_is_refused(rated_api):
    client, store, _, traced, _ = rated_api
    question = store.get_chat(1).messages[0].id

    assert client.put(f"/api/messages/{question}/rating", json={"value": "up"}).status_code == 404
    assert client.put("/api/messages/9999/rating", json={"value": "up"}).status_code == 404
    assert client.put(f"/api/messages/{traced}/rating", json={"value": "great"}).status_code == 422
    assert client.put(f"/api/messages/{traced}/rating", json={"value": "up", "comment": "x" * 2001}).status_code == 422


def test_the_rating_guide_is_served_as_markdown(rated_api, tmp_path, monkeypatch):
    _, store, *_ = rated_api
    from pathlib import Path

    monkeypatch.setenv("KA_API__RATING_GUIDE", str(Path(__file__).parent.parent / "docs" / "rating-guide.md"))  # the real file
    reply = TestClient(create_app(load_settings(), lambda *a: None, store)).get("/api/rating-guide")
    assert reply.headers["content-type"].startswith("text/markdown") and reply.text.startswith("# How to rate an answer")

    monkeypatch.setenv("KA_API__RATING_GUIDE", str(tmp_path / "missing.md"))
    missing = TestClient(create_app(load_settings(), lambda *a: None, store))
    assert missing.get("/api/rating-guide").status_code == 404


# --- the commands -------------------------------------------------------------------


def rate_two(store):
    chat_id = store.start_chat("How do I boil water?")
    good = store.add_answer(chat_id, "Boil it [1].", AnswerDetails("m", "boil water", [1], SOURCES, {}, TRACE))
    store.add_question(chat_id, "And salt?")
    bad = store.add_answer(chat_id, "Add a spoon [2].", AnswerDetails("m2", "salt", [2], SOURCES))
    store.rate(good, 1, "")
    store.rate(bad, -1, "wrong: it is 1 teaspoon, Water Handbook p. 12")


def test_ratings_list_prints_one_line_per_rated_answer(chat_store, capsys):
    rate_two(chat_store)

    assert main(["ratings", "list"]) == 0
    lines = capsys.readouterr().out.splitlines()

    assert len(lines) == 2
    assert "up" in lines[0] and "How do I boil water?" in lines[0]
    assert "down" in lines[1] and "And salt?" in lines[1] and "1 teaspoon" in lines[1]


def test_ratings_list_of_nothing_says_how_to_start(chat_store, capsys):
    assert main(["ratings", "list"]) == 0

    assert "rate an answer in the chat" in capsys.readouterr().out


def test_export_gives_json_lines_with_the_question_answer_sources_model_rating_and_comment(chat_store, capsys):
    rate_two(chat_store)

    assert main(["ratings", "export", "--rating", "down"]) == 0
    (line,) = capsys.readouterr().out.splitlines()
    record = json.loads(line)

    assert record["rating"] == "down" and record["comment"].startswith("wrong: it is 1 teaspoon")
    assert (record["question"], record["answer"], record["model"]) == ("And salt?", "Add a spoon [2].", "m2")
    assert [(s["number"], s["cited"]) for s in record["sources"]] == [(1, False), (2, True)]
    assert record["sources"][0]["title"] == "Water Handbook" and record["sources"][0]["text"] == "Boil it."
    assert {"chat_id", "message_id", "rated_at", "keywords", "trace_id"} <= record.keys()


def test_export_to_a_file_writes_every_rating_and_says_how_many(chat_store, tmp_path, capsys):
    rate_two(chat_store)
    target = tmp_path / "out" / "rated.jsonl"

    assert main(["ratings", "export", "--output", str(target)]) == 0

    assert [json.loads(line)["rating"] for line in target.read_text().splitlines()] == ["up", "down"]
    assert "wrote 2 rated answers" in capsys.readouterr().err


def test_the_ratings_commands_name_a_stopped_postgres(free_port, monkeypatch, capsys):
    from pathlib import Path

    monkeypatch.setenv("KA_SERVICES__POSTGRES_PORT", str(free_port))
    monkeypatch.setenv("KA_CHATS__MIGRATIONS_DIR", str(Path(__file__).parent.parent / "migrations"))

    assert main(["ratings", "list"]) == 1

    assert "docker compose up -d" in capsys.readouterr().err
