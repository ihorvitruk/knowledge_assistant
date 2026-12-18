"""The HTTP API (ADR 0008, step 17): fakes for the search and Ollama, a real throwaway Postgres for the chats."""

import asyncio
import json
import socket
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest
from conftest import chat_chunk, usage_chunk
from fastapi.testclient import TestClient

from knowledge_assistant.api import create_app
from knowledge_assistant.api.server import port_is_free, serve
from knowledge_assistant.config import load_settings
from knowledge_assistant.search import SearchFailed
from knowledge_assistant.search.books import Result
from knowledge_assistant.search.combined import Candidate, Combined, Ranked
from knowledge_assistant.wiki.articles import WikiPassage
from knowledge_assistant.wiki.search import WikiResult
from knowledge_assistant.index.qdrant import Hit

ANSWER = [chat_chunk("Boil it for a minute [1]."), chat_chunk(" Water boils at 100 degrees [2]."), usage_chunk(900, 12)]

BOOK = {"text": "Boil water for one minute.", "book": "water.pdf", "title": "Water Handbook", "author": "Jane Author", "kind": "page", "location": "12"}
ARTICLE = WikiPassage("Wikipedia", "Water", "Safety", "Water boils at 100 degrees.", 3, "http://k/content/w/Water", 0)


def found() -> Combined:
    book = Candidate("books", BOOK["text"], BOOK["book"], Result(Hit("1", 0.0, BOOK), 1, None))
    wiki = Candidate("wiki", ARTICLE.text, ARTICLE.url, WikiResult(ARTICLE, 0.5))
    return Combined(results=[Ranked(book, 0.9), Ranked(wiki, 0.8)], keywords="boil water", seconds={"total": 1.5})


class Searches:
    """A fake search that remembers what it was asked."""

    def __init__(self, error: Exception | None = None):
        self.calls: list[tuple[str, int, str | None]] = []
        self.llms: list = []  # the model settings each search was given (the keywords follow the chosen model)
        self.error = error

    def __call__(self, question, top, keywords=None, llm=None):
        self.calls.append((question, top, keywords))
        self.llms.append(llm)
        if self.error:
            raise self.error
        return found()


@pytest.fixture
def api(chat_settings, chat_store, fake_ollama, monkeypatch):
    """(client, searches, ollama, store): the app over a fake Ollama, a fake search and a new database."""
    ollama = fake_ollama(chunks=ANSWER, installed=["ornith:35b", "flint:40b"])
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", ollama.base_url)
    settings = load_settings()
    searches = Searches()
    return TestClient(create_app(settings, searches, chat_store)), searches, ollama, chat_store


# --- POST /api/chat ------------------------------------------------------------


def test_a_question_gets_the_answer_with_its_sources_and_details_in_a_new_chat(api):
    client, searches, _, _ = api

    reply = client.post("/api/chat", json={"question": "How do I boil water?"})

    assert reply.status_code == 200
    body = reply.json()
    assert body["title"] == "How do I boil water?"
    assert (body["question"]["role"], body["question"]["position"]) == ("question", 1)
    answer = body["answer"]
    assert (answer["role"], answer["position"]) == ("answer", 2)
    assert answer["content"] == "Boil it for a minute [1]. Water boils at 100 degrees [2]."
    assert answer["answer"]["cited"] == [1, 2] and answer["answer"]["keywords"] == "boil water"
    assert [source["title"] for source in answer["answer"]["sources"]] == ["Water Handbook", "Water"]
    assert answer["answer"]["details"]["generation"]["prompt_tokens"] == 900
    assert searches.calls == [("How do I boil water?", 8, None)]


def test_the_answer_is_saved_so_the_chat_can_be_opened_later(api):
    client, _, _, store = api
    chat_id = client.post("/api/chat", json={"question": "How do I boil water?"}).json()["chat_id"]

    saved = store.get_chat(chat_id)

    assert [m.role for m in saved.messages] == ["question", "answer"]
    assert saved.messages[1].answer.cited == [1, 2]


def test_a_second_question_can_go_into_the_same_chat(api):
    client, _, _, store = api
    chat_id = client.post("/api/chat", json={"question": "First?"}).json()["chat_id"]

    body = client.post("/api/chat", json={"question": "Second?", "chat_id": chat_id}).json()

    assert body["chat_id"] == chat_id and body["title"] == "First?"
    assert (body["question"]["position"], body["answer"]["position"]) == (3, 4)
    assert len(store.list_chats()) == 1


def test_a_chat_that_does_not_exist_is_refused_before_the_search_starts(api):
    client, searches, ollama, _ = api

    reply = client.post("/api/chat", json={"question": "Second?", "chat_id": 999})

    assert reply.status_code == 404 and "no chat 999" in reply.json()["detail"]
    assert searches.calls == [] and ollama.requests == []


def test_the_model_of_the_request_writes_the_answer_and_is_recorded_with_it(api):
    client, _, ollama, _ = api

    body = client.post("/api/chat", json={"question": "Q?", "model": "flint:40b"}).json()

    assert ollama.requests[-1]["model"] == "flint:40b"
    assert body["answer"]["answer"]["model"] == "flint:40b"


def test_without_a_model_the_configured_one_writes_the_answer(api):
    client, _, ollama, _ = api

    body = client.post("/api/chat", json={"question": "Q?"}).json()

    assert ollama.requests[-1]["model"] == "ornith:35b" and body["answer"]["answer"]["model"] == "ornith:35b"


def test_the_thinking_level_and_the_number_of_passages_are_passed_on(api):
    client, searches, ollama, _ = api

    client.post("/api/chat", json={"question": "Q?", "thinking": "none", "top": 3})

    assert ollama.requests[-1]["reasoning_effort"] == "none"
    assert searches.calls[-1][1] == 3


@pytest.mark.parametrize(
    "body", [{"question": "  "}, {"question": ""}, {}, {"question": "Q?", "thinking": "wild"}, {"question": "Q?", "top": 0}]
)
def test_a_bad_request_is_refused_and_nothing_is_asked(api, body):
    client, searches, ollama, store = api

    assert client.post("/api/chat", json=body).status_code == 422
    assert searches.calls == [] and ollama.requests == [] and store.list_chats() == []


def test_an_ollama_that_fails_is_reported_in_words_and_nothing_is_saved(chat_settings, chat_store, fake_ollama, monkeypatch):
    ollama = fake_ollama(chat_status=404, chat_error="model 'nope' not found")
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", ollama.base_url)
    client = TestClient(create_app(load_settings(), Searches(), chat_store))

    reply = client.post("/api/chat", json={"question": "Q?", "model": "nope"})

    assert reply.status_code == 502 and "not installed" in reply.json()["detail"]
    assert chat_store.list_chats() == []


def test_an_ollama_that_is_not_running_is_reported_in_words(chat_settings, chat_store, free_port, monkeypatch):
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", f"http://127.0.0.1:{free_port}/v1")
    client = TestClient(create_app(load_settings(), Searches(), chat_store))

    reply = client.post("/api/chat", json={"question": "Q?"})

    assert reply.status_code == 502 and "cannot reach Ollama" in reply.json()["detail"]
    assert chat_store.list_chats() == []


def test_a_search_that_fails_is_reported_in_words_and_the_model_is_not_asked(chat_settings, chat_store, fake_ollama, monkeypatch):
    ollama = fake_ollama(chunks=ANSWER)
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", ollama.base_url)
    searches = Searches(SearchFailed("neither the books nor Wikipedia could be searched"))
    client = TestClient(create_app(load_settings(), searches, chat_store))

    reply = client.post("/api/chat", json={"question": "Q?"})

    assert reply.status_code == 502 and "neither the books" in reply.json()["detail"]
    assert ollama.requests == []


def test_a_chat_store_that_is_down_is_reported_in_words(chat_settings, fake_ollama, monkeypatch, free_port):
    from knowledge_assistant.chats import ChatStore

    ollama = fake_ollama(chunks=ANSWER)
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", ollama.base_url)
    broken = ChatStore(f"host=127.0.0.1 port={free_port} user=x dbname=x connect_timeout=1")
    client = TestClient(create_app(load_settings(), Searches(), broken))

    reply = client.post("/api/chat", json={"question": "Q?"})

    assert reply.status_code == 503 and "chat store" in reply.json()["detail"]
    assert client.get("/api/chats").status_code == 503


# --- tracing ---------------------------------------------------------------------


def test_a_question_leaves_one_trace_with_the_search_and_the_model_inside(api):
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from knowledge_assistant import tracing

    _, searches, _, store = api
    inside_the_trace = []
    original = searches.__call__

    def traced_search(question, top, keywords=None, llm=None):
        with tracing.span("search_probe"):  # runs in a worker thread, like the real search
            inside_the_trace.append(True)
        return original(question, top, keywords)

    memory = InMemorySpanExporter()
    tracing.start(processor=SimpleSpanProcessor(memory))
    try:
        traced = TestClient(create_app(load_settings(), traced_search, store))
        traced.post("/api/chat", json={"question": "Q?"})
    finally:
        tracing.stop()

    spans = {s.name: s for s in memory.get_finished_spans()}
    assert inside_the_trace and {"ask", "answer", "search_probe"} <= set(spans)
    root = spans["ask"].context.span_id
    assert spans["answer"].parent.span_id == root and spans["search_probe"].parent.span_id == root
    assert spans["ask"].attributes["langfuse.environment"] == "chat"
    assert spans["ask"].attributes["langfuse.observation.output"].startswith("Boil it")


# --- the chats -----------------------------------------------------------------


def test_the_chats_are_listed_newest_first_with_their_titles(api):
    client, _, _, _ = api
    client.post("/api/chat", json={"question": "First?"})
    client.post("/api/chat", json={"question": "Second?"})

    listed = client.get("/api/chats").json()

    assert [chat["title"] for chat in listed] == ["Second?", "First?"]
    assert listed[0]["messages"] == 2


def test_an_opened_chat_has_its_questions_answers_sources_and_details(api):
    client, _, _, _ = api
    chat_id = client.post("/api/chat", json={"question": "How do I boil water?"}).json()["chat_id"]

    chat = client.get(f"/api/chats/{chat_id}").json()

    assert [m["role"] for m in chat["messages"]] == ["question", "answer"]
    assert chat["messages"][0]["answer"] is None
    answer = chat["messages"][1]["answer"]
    assert answer["cited"] == [1, 2] and answer["sources"][0]["link"] == "water.pdf"
    assert "search_seconds" in answer["details"]


def test_a_chat_can_be_deleted_and_is_then_gone(api):
    client, _, _, _ = api
    chat_id = client.post("/api/chat", json={"question": "Q?"}).json()["chat_id"]

    assert client.delete(f"/api/chats/{chat_id}").status_code == 204

    assert client.get(f"/api/chats/{chat_id}").status_code == 404
    assert client.delete(f"/api/chats/{chat_id}").status_code == 404
    assert client.get("/api/chats").json() == []


# --- the models and the health ---------------------------------------------------


GEMINI_KEY = "AIza-test-key-0123456789"


def picker(chat_settings, chat_store, fake_ollama, monkeypatch, *, ollama: str | None, gemini: str | None):
    """The app with the two providers in one of their states (story 9.3).

    ollama: "up" (two models), "empty" (running without models) or None (down, a closed port).
    gemini: "key" (a key and two models) or None (no key).
    """
    free = socket.socket()
    free.bind(("127.0.0.1", 0))
    closed = f"http://127.0.0.1:{free.getsockname()[1]}/v1"
    free.close()
    if ollama is None:
        monkeypatch.setenv("KA_OLLAMA__BASE_URL", closed)
    else:
        local = fake_ollama(chunks=ANSWER, installed=["ornith:35b", "flint:40b"] if ollama == "up" else [])
        monkeypatch.setenv("KA_OLLAMA__BASE_URL", local.base_url)
    online = None
    if gemini is not None:
        online = fake_ollama(chunks=ANSWER, installed=["gemini-test-flash", "gemini-test-lite", "text-embedding-test"])
        monkeypatch.setenv("KA_GEMINI__BASE_URL", online.base_url)
        monkeypatch.setenv("KA_GEMINI__API_KEY", GEMINI_KEY)
    searches = Searches()
    return TestClient(create_app(load_settings(), searches, chat_store)), searches, online


def providers_of(client) -> dict:
    reply = client.get("/api/models")
    assert reply.status_code == 200
    return {provider["name"]: provider for provider in reply.json()["providers"]}


def test_both_providers_available_lists_the_models_of_each_and_marks_the_online_one(chat_settings, chat_store, fake_ollama, monkeypatch):
    client, _, _ = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama="up", gemini="key")

    body = client.get("/api/models").json()
    by_name = providers_of(client)

    assert (body["default_provider"], body["default_model"]) == ("ollama", "ornith:35b")
    assert [p["name"] for p in body["providers"]] == ["ollama", "gemini"]
    assert by_name["ollama"] == {"name": "ollama", "label": "Ollama (this computer)", "online": False, "available": True, "models": ["flint:40b", "ornith:35b"], "hint": "", "blocked": {}}
    assert (by_name["gemini"]["online"], by_name["gemini"]["available"]) == (True, True)
    assert by_name["gemini"]["models"] == ["gemini-test-flash", "gemini-test-lite"]  # the embedding model is not a text model


def test_with_ollama_down_the_models_still_answer_and_the_local_provider_says_why(chat_settings, chat_store, fake_ollama, monkeypatch):
    client, _, _ = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama=None, gemini="key")

    by_name = providers_of(client)

    assert by_name["ollama"]["available"] is False and by_name["ollama"]["models"] == []
    assert "not running" in by_name["ollama"]["hint"] and "ollama serve" in by_name["ollama"]["hint"]
    assert by_name["gemini"]["available"] is True


def test_ollama_that_runs_without_models_is_unavailable_with_its_own_hint(chat_settings, chat_store, fake_ollama, monkeypatch):
    client, _, _ = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama="empty", gemini="key")

    hint = providers_of(client)["ollama"]["hint"]

    assert "has no models" in hint and "ollama pull" in hint


def test_without_a_gemini_key_the_provider_says_which_key_goes_in_which_file(chat_settings, chat_store, fake_ollama, monkeypatch):
    client, _, _ = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama="up", gemini=None)

    by_name = providers_of(client)

    assert by_name["gemini"]["available"] is False and by_name["gemini"]["models"] == []
    assert "secrets.toml" in by_name["gemini"]["hint"] and "api_key" in by_name["gemini"]["hint"] and GEMINI_KEY not in by_name["gemini"]["hint"]
    assert by_name["ollama"]["available"] is True


def test_with_both_unavailable_the_models_route_still_answers_and_names_both_reasons(chat_settings, chat_store, fake_ollama, monkeypatch):
    client, _, _ = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama=None, gemini=None)

    body = client.get("/api/models").json()

    assert [(p["name"], p["available"]) for p in body["providers"]] == [("ollama", False), ("gemini", False)]
    assert "ollama serve" in body["providers"][0]["hint"] and "secrets.toml" in body["providers"][1]["hint"]
    assert (body["default_provider"], body["default_model"]) == ("ollama", "ornith:35b")  # the config's, even if nothing can answer


def test_a_gemini_that_cannot_be_reached_is_unavailable_with_the_providers_words_and_without_the_key(chat_settings, chat_store, fake_ollama, monkeypatch, free_port):
    client, _, _ = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama="up", gemini="key")
    monkeypatch.setenv("KA_GEMINI__BASE_URL", f"http://127.0.0.1:{free_port}/v1beta/openai/")
    client = TestClient(create_app(load_settings(), Searches(), chat_store))

    gemini = providers_of(client)["gemini"]

    assert gemini["available"] is False and "Google AI Studio" in gemini["hint"] and GEMINI_KEY not in gemini["hint"]


def test_a_question_to_an_online_model_goes_to_that_provider_and_is_recorded_with_it(chat_settings, chat_store, fake_ollama, monkeypatch):
    client, searches, online = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama=None, gemini="key")

    body = client.post("/api/chat", json={"question": "Q?", "provider": "gemini", "model": "gemini-test-flash"}).json()

    assert online.requests[-1]["model"] == "gemini-test-flash" and online.auth_headers[-1] == f"Bearer {GEMINI_KEY}"
    assert body["answer"]["answer"]["model"] == "gemini-test-flash"
    assert body["answer"]["answer"]["details"]["provider"] == "gemini"


def test_the_keywords_follow_the_chosen_provider_not_the_configured_one(chat_settings, chat_store, fake_ollama, monkeypatch):
    """Config says Gemini, the person picks a local model: nothing may go online, the keywords call included."""
    _, _, _ = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama="up", gemini="key")
    monkeypatch.setenv("KA_LLM__PROVIDER", "gemini")
    monkeypatch.setenv("KA_LLM__ANSWER_MODEL", "gemini-test-flash")
    searches = Searches()
    client = TestClient(create_app(load_settings(), searches, chat_store))

    client.post("/api/chat", json={"question": "Q?", "provider": "ollama", "model": "flint:40b"})

    llm = searches.llms[-1]
    assert (llm.provider, llm.keywords_provider_name, llm.keywords_model_name) == ("ollama", "ollama", "flint:40b")


def test_asking_an_online_model_without_a_key_is_refused_before_the_search(chat_settings, chat_store, fake_ollama, monkeypatch):
    client, searches, _ = picker(chat_settings, chat_store, fake_ollama, monkeypatch, ollama="up", gemini=None)

    reply = client.post("/api/chat", json={"question": "Q?", "provider": "gemini", "model": "gemini-test-flash"})

    assert reply.status_code == 502 and "secrets.toml" in reply.json()["detail"]
    assert searches.calls == [] and client.get("/api/chats").json() == []


LIMIT_ZERO = json.dumps([{"error": {"code": 429, "message": "Quota exceeded for metric: free_tier_input_token_count, limit: 0, model: gemini-test-flash"}}])


def no_quota_app(chat_settings, chat_store, fake_ollama, monkeypatch, models=("gemini-test-flash", "gemini-test-lite")):
    """The app with a Ollama that is up and a Gemini whose chat answers 429 with `limit: 0`."""
    local = fake_ollama(chunks=ANSWER, installed=["ornith:35b"])
    online = fake_ollama(chat_status=429, chat_body=LIMIT_ZERO, installed=list(models))
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", local.base_url)
    monkeypatch.setenv("KA_GEMINI__BASE_URL", online.base_url)
    monkeypatch.setenv("KA_GEMINI__API_KEY", GEMINI_KEY)
    return TestClient(create_app(load_settings(), Searches(), chat_store))


def test_a_model_with_no_free_quota_fails_once_with_the_providers_words_and_is_then_greyed_out(chat_settings, chat_store, fake_ollama, monkeypatch):
    client = no_quota_app(chat_settings, chat_store, fake_ollama, monkeypatch)
    assert providers_of(client)["gemini"]["blocked"] == {}

    reply = client.post("/api/chat", json={"question": "Q?", "provider": "gemini", "model": "gemini-test-flash"})

    assert reply.status_code == 502 and "no free quota" in reply.json()["detail"] and "Waiting will not help" in reply.json()["detail"]
    gemini = providers_of(client)["gemini"]
    assert gemini["available"] is True and gemini["models"] == ["gemini-test-lite"]
    assert list(gemini["blocked"]) == ["gemini-test-flash"] and "limit: 0" in gemini["blocked"]["gemini-test-flash"]


def test_an_ordinary_429_does_not_grey_the_model_out(chat_settings, chat_store, fake_ollama, monkeypatch):
    local = fake_ollama(chunks=ANSWER, installed=["ornith:35b"])
    online = fake_ollama(chat_status=429, chat_error="Resource has been exhausted (e.g. check quota).", installed=["gemini-test-flash"])
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", local.base_url)
    monkeypatch.setenv("KA_GEMINI__BASE_URL", online.base_url)
    monkeypatch.setenv("KA_GEMINI__API_KEY", GEMINI_KEY)
    client = TestClient(create_app(load_settings(), Searches(), chat_store))

    assert client.post("/api/chat", json={"question": "Q?", "provider": "gemini", "model": "gemini-test-flash"}).status_code == 502

    assert providers_of(client)["gemini"]["blocked"] == {} and providers_of(client)["gemini"]["models"] == ["gemini-test-flash"]


def test_when_every_gemini_model_has_no_quota_the_provider_is_unavailable_with_its_own_hint(chat_settings, chat_store, fake_ollama, monkeypatch):
    client = no_quota_app(chat_settings, chat_store, fake_ollama, monkeypatch, models=("gemini-test-flash",))

    client.post("/api/chat", json={"question": "Q?", "provider": "gemini", "model": "gemini-test-flash"})

    gemini = providers_of(client)["gemini"]
    assert gemini["available"] is False and "no free quota" in gemini["hint"]


def test_the_no_quota_memory_is_in_the_running_server_only(chat_settings, chat_store, fake_ollama, monkeypatch):
    """No file is written, and a new server (a restart) knows nothing until a question fails again."""
    client = no_quota_app(chat_settings, chat_store, fake_ollama, monkeypatch)
    client.post("/api/chat", json={"question": "Q?", "provider": "gemini", "model": "gemini-test-flash"})
    assert list(providers_of(client)["gemini"]["blocked"]) == ["gemini-test-flash"]

    assert not list(chat_settings.gemini.models_cache.parent.glob("*quota*"))  # nothing on disk
    restarted = TestClient(create_app(load_settings(), Searches(), chat_store))
    assert providers_of(restarted)["gemini"]["blocked"] == {}


def test_an_unknown_provider_in_a_question_is_refused(api):
    client, searches, _, _ = api

    reply = client.post("/api/chat", json={"question": "Q?", "provider": "skynet"})

    assert reply.status_code == 422 and searches.calls == []


def test_health_lists_every_check_and_is_ok_only_if_all_are(api, monkeypatch):
    from knowledge_assistant.checks import CheckResult

    monkeypatch.setattr(
        "knowledge_assistant.api.app.run_checks", lambda settings: [CheckResult("qdrant", True, "ready"), CheckResult("kiwix", False, "down", "docker compose up -d")]
    )
    client, _, _, _ = api

    body = client.get("/api/health").json()

    assert body["ok"] is False
    assert [(c["name"], c["ok"]) for c in body["checks"]] == [("qdrant", True), ("kiwix", False)]
    assert body["checks"][1]["hint"] == "docker compose up -d"


# --- Stop: cancelling a question ---------------------------------------------------


class SlowOllama:
    """An Ollama that takes the request and then says nothing, like a model that is reading a long prompt.

    `started` is set when the request arrived; `closed` is set when the client hangs up, which is what a Stop must cause.
    """

    def __init__(self):
        self.started = threading.Event()
        self.closed = threading.Event()
        self.release = threading.Event()
        owner = self

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                self.rfile.read(int(self.headers["Content-Length"]))
                owner.started.set()
                self.connection.settimeout(0.05)
                while not owner.release.is_set():
                    try:
                        if self.connection.recv(1) == b"":
                            owner.closed.set()
                            return
                    except TimeoutError:
                        continue
                    except OSError:
                        owner.closed.set()
                        return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for chunk in ANSWER:
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")

            def log_message(self, *args):
                pass

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True).start()
        self.base_url = f"http://127.0.0.1:{self.server.server_port}/v1"

    def stop(self):
        self.release.set()
        self.server.shutdown()
        self.server.server_close()


@pytest.fixture
def slow_ollama():
    server = SlowOllama()
    yield server
    server.stop()


async def post_over_asgi(app, question: str, *, hang_up_after: float | None = None):
    """Call `POST /api/chat` straight through ASGI, so the client can hang up like a browser does on Stop.

    Returns (status, body); status is None when the app never sent a response (the client was already gone).
    """
    body = json.dumps({"question": question}).encode()
    scope = {
        "type": "http", "asgi": {"version": "3.0"}, "http_version": "1.1", "method": "POST", "scheme": "http",
        "path": "/api/chat", "raw_path": b"/api/chat", "query_string": b"", "root_path": "", "server": ("127.0.0.1", 8000),
        "client": ("127.0.0.1", 1), "headers": [(b"content-type", b"application/json"), (b"content-length", str(len(body)).encode())],
    }  # fmt: skip
    sent_body = False
    sent: list[dict] = []
    started = time.monotonic()

    async def receive():
        # Like a real server: the disconnect is a message that is there once the client has gone, never a wait.
        nonlocal sent_body
        if not sent_body:
            sent_body = True
            return {"type": "http.request", "body": body, "more_body": False}
        if hang_up_after is not None and time.monotonic() - started >= hang_up_after:
            return {"type": "http.disconnect"}
        await asyncio.Event().wait()

    async def send(message):
        sent.append(message)

    await app(scope, receive, send)
    status = next((m["status"] for m in sent if m["type"] == "http.response.start"), None)
    return status, b"".join(m.get("body", b"") for m in sent if m["type"] == "http.response.body")


def wait_for(event: threading.Event, seconds: float = 5.0) -> bool:
    return event.wait(seconds)


def test_stop_during_the_wait_for_the_model_closes_the_connection_to_ollama_and_saves_nothing(chat_settings, chat_store, slow_ollama, monkeypatch):
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", slow_ollama.base_url)
    app = create_app(load_settings(), Searches(), chat_store)

    async def scenario():
        started = time.perf_counter()
        status, _ = await post_over_asgi(app, "Q?", hang_up_after=0.5)
        return status, time.perf_counter() - started

    status, seconds = asyncio.run(scenario())

    assert slow_ollama.started.is_set() and wait_for(slow_ollama.closed), "Ollama was not hung up on"
    assert status in (None, 499) and seconds < 3
    assert chat_store.list_chats() == []


def test_after_a_stop_the_next_question_is_answered(chat_settings, chat_store, slow_ollama, monkeypatch):
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", slow_ollama.base_url)
    app = create_app(load_settings(), Searches(), chat_store)

    async def scenario():
        await post_over_asgi(app, "Q?", hang_up_after=0.3)
        slow_ollama.release.set()  # the next request is answered at once
        return await post_over_asgi(app, "Q again?")

    status, body = asyncio.run(scenario())

    assert status == 200 and json.loads(body)["answer"]["content"].startswith("Boil it")
    assert len(chat_store.list_chats()) == 1


def test_a_second_question_while_one_is_answered_gets_busy(chat_settings, chat_store, slow_ollama, monkeypatch):
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", slow_ollama.base_url)
    app = create_app(load_settings(), Searches(), chat_store, busy_grace_seconds=0.2)

    async def scenario():
        first = asyncio.create_task(post_over_asgi(app, "First?", hang_up_after=2.5))
        while not slow_ollama.started.is_set():
            await asyncio.sleep(0.02)
        second = await post_over_asgi(app, "Second?")
        await first
        return second

    status, body = asyncio.run(scenario())

    assert status == 429 and "another question" in json.loads(body)["detail"]


def test_a_question_right_after_a_stop_waits_for_the_stop_instead_of_being_refused(chat_settings, chat_store, slow_ollama, monkeypatch):
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", slow_ollama.base_url)
    app = create_app(load_settings(), Searches(), chat_store, busy_grace_seconds=3.0)

    async def scenario():
        first = asyncio.create_task(post_over_asgi(app, "First?", hang_up_after=0.5))
        while not slow_ollama.started.is_set():
            await asyncio.sleep(0.02)
        slow_ollama.release.set()  # whatever arrives next is answered at once
        second = await post_over_asgi(app, "Second?")
        await first
        return second

    status, _ = asyncio.run(scenario())

    assert status == 200


# --- starting ------------------------------------------------------------------------


def test_a_port_in_use_is_not_free():
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        assert not port_is_free("127.0.0.1", holder.getsockname()[1])


def test_a_free_port_is_free(free_port):
    assert port_is_free("127.0.0.1", free_port)


def test_serve_says_what_to_do_when_the_port_is_taken(capsys, monkeypatch):
    with socket.socket() as holder:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        monkeypatch.setenv("KA_API__PORT", str(holder.getsockname()[1]))

        assert serve(load_settings(), lambda settings: pytest.fail("the models must not load")) == 1

    assert "already in use" in capsys.readouterr().err


# --- the chat UI (step 18) --------------------------------------------------------


def with_ui(api, tmp_path, monkeypatch, built: bool):
    """The same app, with `[api] ui_dir` pointing at a folder that holds a built UI (or at an empty one)."""
    ui = tmp_path / "dist"
    if built:
        (ui / "assets").mkdir(parents=True)
        (ui / "index.html").write_text("<!doctype html><title>Knowledge Assistant</title><div id=root></div>")
        (ui / "assets" / "app.js").write_text("console.log('ui')")
    monkeypatch.setenv("KA_API__UI_DIR", str(ui))
    client, searches, _, store = api
    return TestClient(create_app(load_settings(), searches, store))


def test_the_built_ui_is_served_at_the_root(api, tmp_path, monkeypatch):
    client = with_ui(api, tmp_path, monkeypatch, built=True)
    reply = client.get("/")
    assert reply.status_code == 200 and "text/html" in reply.headers["content-type"]
    assert "<div id=root>" in reply.text


def test_the_files_of_the_ui_are_served_under_assets(api, tmp_path, monkeypatch):
    client = with_ui(api, tmp_path, monkeypatch, built=True)
    assert client.get("/assets/app.js").text == "console.log('ui')"


def test_an_unbuilt_ui_gives_a_page_that_says_how_to_build_it(api, tmp_path, monkeypatch):
    client = with_ui(api, tmp_path, monkeypatch, built=False)
    reply = client.get("/")
    assert reply.status_code == 200 and "npm run build" in reply.text
    assert client.get("/api/health").status_code == 200  # the API works without the UI


def test_the_api_routes_win_over_the_ui(api, tmp_path, monkeypatch):
    client = with_ui(api, tmp_path, monkeypatch, built=True)
    assert providers_of(client)["ollama"]["models"] == ["flint:40b", "ornith:35b"]
    assert client.get("/api/chats/999").status_code == 404
    assert client.get("/docs").status_code == 200


# --- the link to the trace (step 19, story 7.3) -----------------------------------


def test_an_answer_made_without_tracing_has_no_trace_link(api):
    client, _, _, _ = api

    answer = client.post("/api/chat", json={"question": "Q?"}).json()["answer"]["answer"]

    assert answer["trace_id"] is None and answer["trace_url"] is None


def test_an_answer_made_with_tracing_links_to_its_trace_in_the_reply_and_in_the_saved_chat(api):
    from opentelemetry.sdk.trace.export import SimpleSpanProcessor
    from opentelemetry.sdk.trace.export.in_memory_span_exporter import InMemorySpanExporter

    from knowledge_assistant import tracing

    _, searches, _, store = api
    memory = InMemorySpanExporter()
    tracing.start(processor=SimpleSpanProcessor(memory))
    try:
        traced = TestClient(create_app(load_settings(), searches, store))
        reply = traced.post("/api/chat", json={"question": "Q?"}).json()
    finally:
        tracing.stop()

    trace_id = {s.name: s for s in memory.get_finished_spans()}["ask"].context.trace_id
    expected = format(trace_id, "032x")
    answer = reply["answer"]["answer"]
    assert answer["trace_id"] == expected
    assert answer["trace_url"] == f"http://localhost:3000/trace/{expected}"
    again = traced.get(f"/api/chats/{reply['chat_id']}").json()["messages"][1]["answer"]
    assert (again["trace_id"], again["trace_url"]) == (expected, answer["trace_url"])


# --- the books of the library (step 19) ---------------------------------------------


@pytest.fixture
def books_client(api, tmp_path, monkeypatch):
    (tmp_path / "books").mkdir()
    (tmp_path / "books" / "water.pdf").write_bytes(b"%PDF-1.4 fake")
    (tmp_path / "books" / "notes.txt").write_text("not a pdf")
    (tmp_path / "secret.pdf").write_bytes(b"%PDF-1.4 outside the library")
    monkeypatch.setenv("KA_LIBRARY__BOOKS_DIR", str(tmp_path / "books"))
    _, searches, _, store = api
    return TestClient(create_app(load_settings(), searches, store))


def test_a_pdf_of_the_library_is_served_inline(books_client):
    reply = books_client.get("/api/books/water.pdf")

    assert reply.status_code == 200 and reply.content == b"%PDF-1.4 fake"
    assert reply.headers["content-type"] == "application/pdf"


@pytest.mark.parametrize("path", ["notes.txt", "missing.pdf", "../secret.pdf", "%2e%2e/secret.pdf", "..%2Fsecret.pdf"])
def test_only_pdfs_inside_the_library_are_served(books_client, path):
    assert books_client.get(f"/api/books/{path}").status_code == 404
