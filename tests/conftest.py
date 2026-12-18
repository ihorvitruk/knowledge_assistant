import json
import os
import socket
import threading
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest


@pytest.fixture(autouse=True)
def isolated_environment(tmp_path, monkeypatch):
    """Run every test in an empty folder with no KA_ environment variables.

    Settings are read from `config.toml` in the current folder, so an empty
    folder means "no config file". This keeps tests independent of the real
    config.toml in the project and of the shell they run in.
    """
    monkeypatch.chdir(tmp_path)
    for name in list(os.environ):
        if name.startswith("KA_"):
            monkeypatch.delenv(name)


@pytest.fixture
def free_port() -> int:
    """A local port where nothing listens, to stand for a service that is down."""
    with socket.socket() as sock:
        sock.bind(("127.0.0.1", 0))
        return sock.getsockname()[1]


@pytest.fixture
def serve():
    """Start a tiny local HTTP server and return its base URL.

    Usage: `url = serve({"/path": (200, "body")})`. Paths that are not in the
    dictionary answer 404. Servers are stopped after the test.
    """
    servers: list[ThreadingHTTPServer] = []

    def start(routes: dict[str, tuple[int, str]]) -> str:
        class Handler(BaseHTTPRequestHandler):
            def do_GET(self):
                status, body = routes.get(self.path.split("?")[0], (404, "not found"))
                data = body.encode()
                self.send_response(status)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):  # keep the test output quiet
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        ).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start

    for server in servers:
        server.shutdown()
        server.server_close()


@dataclass
class FakeOllama:
    """A fake Ollama: an OpenAI-style chat endpoint, `/api/ps` and `/api/generate` (load and unload)."""

    base_url: str  # ends with /v1, like the setting `ollama.base_url`
    requests: list[dict] = field(default_factory=list)  # JSON bodies of chat requests
    auth_headers: list[str | None] = field(default_factory=list)  # the Authorization header of each POST


def chat_chunk(content: str = "", reasoning: str = "") -> dict:
    """One streamed chunk of a chat answer, shaped like the OpenAI API."""
    delta: dict = {"content": content}
    if reasoning:
        delta["reasoning"] = reasoning
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": "test-model",
        "choices": [{"index": 0, "delta": delta, "finish_reason": None}],
    }


def usage_chunk(prompt: int, completion: int, cached: int = 0) -> dict:
    """The last chunk, sent when the request asks for `include_usage`."""
    return {
        "id": "chatcmpl-test",
        "object": "chat.completion.chunk",
        "created": 0,
        "model": "test-model",
        "choices": [],
        "usage": {
            "prompt_tokens": prompt,
            "completion_tokens": completion,
            "total_tokens": prompt + completion,
            "prompt_tokens_details": {"cached_tokens": cached},
        },
    }


@pytest.fixture
def fake_ollama():
    """Start a fake Ollama. Usage:

        server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(5, 1)])
        server.base_url  # give this to the settings
        server.requests  # what the code under test sent

    `chat_status` and `chat_error` make the chat endpoint fail (`chat_body` is the raw JSON of the error, to copy a provider's own shape); `loaded` is the
    list of models that `/api/ps` reports; `replies` are the answers to chats that are not
    streamed, one after another (the last one repeats); `installed` are the names `/api/tags` lists.
    """
    servers: list[ThreadingHTTPServer] = []

    def start(*, chunks=(), chat_status=200, chat_error="", chat_body=None, loaded=(), replies=(), installed=()) -> FakeOllama:
        fake = FakeOllama(base_url="")
        remaining = list(replies)

        class Handler(BaseHTTPRequestHandler):
            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                fake.requests.append(json.loads(body))
                fake.auth_headers.append(self.headers.get("Authorization"))
                if self.path == "/api/generate":  # loading or unloading a model: Ollama reports how long the load took
                    data = json.dumps({"done": True, "load_duration": 4_500_000_000}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if chat_status != 200:
                    data = (chat_body or json.dumps({"error": {"message": chat_error}})).encode()
                    self.send_response(chat_status)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                if not fake.requests[-1].get("stream"):
                    # A chat that is not streamed: one JSON answer, the next of `replies`.
                    reply = remaining.pop(0) if len(remaining) > 1 else (remaining[0] if remaining else "")
                    data = json.dumps(
                        {
                            "id": "chatcmpl-test",
                            "object": "chat.completion",
                            "created": 0,
                            "model": "test-model",
                            "choices": [
                                {"index": 0, "message": {"role": "assistant", "content": reply}, "finish_reason": "stop"}
                            ],
                            "usage": {"prompt_tokens": 5, "completion_tokens": 5, "total_tokens": 10},
                        }
                    ).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    return
                self.send_response(200)
                self.send_header("Content-Type", "text/event-stream")
                self.end_headers()
                for chunk in chunks:
                    self.wfile.write(f"data: {json.dumps(chunk)}\n\n".encode())
                self.wfile.write(b"data: [DONE]\n\n")

            def do_GET(self):
                if self.path == "/v1/models":  # the standard OpenAI model list, which every provider has
                    data = json.dumps({"object": "list", "data": [{"id": name, "object": "model", "created": 0, "owned_by": "x"} for name in installed]}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                elif self.path in ("/api/ps", "/api/tags"):
                    models = loaded if self.path == "/api/ps" else [{"name": name} for name in installed]
                    data = json.dumps({"models": list(models)}).encode()
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                else:
                    self.send_response(404)
                    self.send_header("Content-Length", "0")
                    self.end_headers()

            def log_message(self, *args):
                pass

        server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(
            target=server.serve_forever, kwargs={"poll_interval": 0.01}, daemon=True
        ).start()
        servers.append(server)
        fake.base_url = f"http://127.0.0.1:{server.server_port}/v1"
        return fake

    yield start

    for server in servers:
        server.shutdown()
        server.server_close()


@dataclass
class FakeQdrant:
    """A fake Qdrant that keeps its collections in memory. It knows only the calls the code makes."""

    url: str
    collections: dict[str, dict] = field(default_factory=dict)  # name -> {"config": ..., "points": {id: point}}
    requests: list[tuple[str, str, dict]] = field(default_factory=list)  # (method, path, JSON body)
    broken: str = ""  # when set, every call fails with this message

    def points(self, collection: str = "books") -> dict[str, dict]:
        return self.collections[collection]["points"]


def _matches(point: dict, condition: dict) -> bool:
    return point["payload"].get(condition["key"]) == condition["match"]["value"]


def _passes(point: dict, filter_: dict | None) -> bool:
    if not filter_:
        return True
    return all(_matches(point, c) for c in filter_.get("must", [])) and not any(
        _matches(point, c) for c in filter_.get("must_not", [])
    )


def _dot_dense(point: dict, query: list[float]) -> float:
    return sum(x * y for x, y in zip(point["vector"]["dense"], query))


def _dot_sparse(point: dict, query: dict) -> float:
    weights = dict(zip(point["vector"]["sparse"]["indices"], point["vector"]["sparse"]["values"]))
    return sum(value * weights.get(index, 0.0) for index, value in zip(query["indices"], query["values"]))


def _ranked(points: dict, query, using: str, limit: int) -> list[tuple[str, float]]:
    score = _dot_dense if using == "dense" else _dot_sparse
    scored = [(key, score(point, query)) for key, point in points.items()]
    scored = [item for item in scored if item[1] > 0]  # a point that shares nothing is not a hit
    return sorted(scored, key=lambda item: -item[1])[:limit]


def _query(points: dict, body: dict) -> list[dict]:
    """Qdrant's query API in miniature: one vector, or a fusion of lists that were fetched first."""
    if "prefetch" in body:
        k = body["query"]["rrf"]["k"] if "rrf" in body["query"] else 2  # {"fusion": "rrf"} uses Qdrant's own k
        fused: dict[str, float] = {}
        for part in body["prefetch"]:
            for rank, (key, _) in enumerate(_ranked(points, part["query"], part["using"], part["limit"])):
                fused[key] = fused.get(key, 0.0) + 1.0 / (k + rank)  # Qdrant counts the ranks from 0
        ranking = sorted(fused.items(), key=lambda item: -item[1])[: body["limit"]]
    else:
        ranking = _ranked(points, body["query"], body["using"], body["limit"])
    wanted = body.get("with_payload")
    found = []
    for key, score in ranking:
        payload = points[key]["payload"]
        if isinstance(wanted, list):
            payload = {k: v for k, v in payload.items() if k in wanted}
        found.append({"id": key, "score": score, "payload": payload})
    return found


@pytest.fixture
def fake_qdrant():
    """Start a fake Qdrant: `server = fake_qdrant()`, then `server.url`, `server.points()`, `server.requests`."""
    servers: list[ThreadingHTTPServer] = []

    def start() -> FakeQdrant:
        fake = FakeQdrant(url="")

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status: int, body: dict) -> None:
                data = json.dumps(body).encode()
                self.send_response(status)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def _handle(self, method: str) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = json.loads(self.rfile.read(length)) if length else {}
                path = self.path.split("?")[0]
                fake.requests.append((method, path, body))
                if fake.broken:
                    self._send(500, {"status": {"error": fake.broken}})
                    return
                parts = path.strip("/").split("/")  # ["collections", name, ...]
                if parts[0] != "collections" or len(parts) < 2:
                    self._send(404, {"status": {"error": "not found"}})
                    return
                name, rest = parts[1], parts[2:]
                collection = fake.collections.get(name)
                if rest == [] and method == "PUT":
                    fake.collections[name] = {"config": body, "points": {}}
                    self._send(200, {"result": True})
                    return
                if collection is None:
                    self._send(404, {"status": {"error": f"Collection `{name}` doesn't exist!"}})
                    return
                if rest == [] and method == "GET":
                    vectors = collection["config"]["vectors"]
                    self._send(200, {"result": {"config": {"params": {"vectors": vectors}}}})
                elif rest == ["index"] and method == "PUT":
                    self._send(200, {"result": {"status": "acknowledged"}})
                elif rest == ["points"] and method == "PUT":
                    for point in body["points"]:
                        collection["points"][point["id"]] = point
                    self._send(200, {"result": {"status": "completed"}})
                elif rest == ["points", "delete"]:
                    for key in [k for k, p in collection["points"].items() if _passes(p, body.get("filter"))]:
                        del collection["points"][key]
                    self._send(200, {"result": {"status": "completed"}})
                elif rest == ["points", "count"]:
                    count = sum(_passes(p, body.get("filter")) for p in collection["points"].values())
                    self._send(200, {"result": {"count": count}})
                elif rest == ["points", "query"]:
                    self._send(200, {"result": {"points": _query(collection["points"], body)}})
                elif rest == ["points", "scroll"]:
                    ids = sorted(collection["points"])
                    start = ids.index(body["offset"]) if body.get("offset") else 0
                    limit = body.get("limit", 10)
                    page, following = ids[start : start + limit], ids[start + limit : start + limit + 1]
                    wanted = body.get("with_payload")
                    result = []
                    for key in page:
                        payload = collection["points"][key]["payload"]
                        if isinstance(wanted, list):
                            payload = {k: v for k, v in payload.items() if k in wanted}
                        result.append({"id": key, "payload": payload})
                    self._send(200, {"result": {"points": result, "next_page_offset": following[0] if following else None}})
                else:
                    self._send(404, {"status": {"error": "not found"}})

            def do_GET(self):
                self._handle("GET")

            def do_PUT(self):
                self._handle("PUT")

            def do_POST(self):
                self._handle("POST")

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
        server.server_close()


@dataclass
class FakeKiwix:
    """A fake kiwix-serve: a catalog, a search for each ZIM, and the pages of articles."""

    url: str
    zims: list[dict] = field(default_factory=list)  # {"id", "name", "title", "language", "tags", "articles", "flavour"}
    results: dict[str, list[tuple[str, str]]] = field(default_factory=dict)  # zim id -> [(title, article path)]
    pages: dict[str, str] = field(default_factory=dict)  # "/content/<zim id>/<path>" -> HTML
    requests: list[str] = field(default_factory=list)  # paths with their query strings
    broken: set[str] = field(default_factory=set)  # zim ids whose search fails


def kiwix_zim(
    zim_id: str, title: str = "A ZIM", *, language: str = "eng", fulltext: bool = True, articles: int = 100, flavour: str = ""
) -> dict:
    tags = f"_pictures:no;_ftindex:{'yes' if fulltext else 'no'}"
    return {"id": zim_id, "name": zim_id.rsplit("_", 1)[0], "title": title, "language": language, "tags": tags,
            "articles": articles, "flavour": flavour}  # fmt: skip


@pytest.fixture
def fake_kiwix():
    """Start a fake kiwix-serve: `server = fake_kiwix()`; fill `server.zims`, `server.results` and `server.pages`."""
    servers: list[ThreadingHTTPServer] = []

    def start() -> FakeKiwix:
        fake = FakeKiwix(url="")

        class Handler(BaseHTTPRequestHandler):
            def _send(self, status: int, body: str, kind: str = "text/html") -> None:
                data = body.encode()
                self.send_response(status)
                self.send_header("Content-Type", kind)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def do_GET(self):
                from urllib.parse import parse_qs, unquote, urlparse

                fake.requests.append(self.path)
                parsed = urlparse(self.path)
                query = parse_qs(parsed.query)
                if parsed.path == "/catalog/v2/entries":
                    entries = "".join(
                        f"<entry><title>{z['title']}</title><language>{z['language']}</language>"
                        f"<name>{z['name']}</name><flavour>{z['flavour']}</flavour><tags>{z['tags']}</tags>"
                        f"<articleCount>{z['articles']}</articleCount>"
                        f'<link type="text/html" href="/content/{z["id"]}" /></entry>'
                        for z in fake.zims
                    )
                    self._send(
                        200,
                        '<feed xmlns="http://www.w3.org/2005/Atom">'
                        f"<totalResults>{len(fake.zims)}</totalResults>{entries}</feed>",
                        "application/xml",
                    )
                elif parsed.path == "/search":
                    zim = query["content"][0]
                    if zim in fake.broken:
                        self._send(500, "boom")
                        return
                    found = fake.results.get(zim, [])[: int(query.get("pageLength", ["10"])[0])]
                    items = "".join(
                        f"<item><title>{title}</title><link>/content/{zim}/{path}</link>"
                        f"<book><title>x</title></book><wordCount>1,234</wordCount></item>"
                        for title, path in found
                    )
                    total = len(fake.results.get(zim, []))
                    self._send(
                        200,
                        '<rss version="2.0" xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/"><channel>'
                        f"<opensearch:totalResults>{total:,}</opensearch:totalResults>{items}</channel></rss>",
                        "application/xml",
                    )
                elif unquote(parsed.path) in fake.pages:
                    self._send(200, fake.pages[unquote(parsed.path)])
                else:
                    self._send(404, "not found")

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
        server.server_close()


# --- Postgres for the chat store (step 16) ---------------------------------------------------------
# These tests use the real Postgres of docker-compose.yml, but never its own database: each test that needs
# a database gets a new one with a random name, and it is dropped afterwards. If Postgres is not running the
# tests are skipped (the rest of the suite needs no service).


@pytest.fixture(scope="session")
def postgres_admin():
    """The address of the compose Postgres, as the owner of a database that can create other databases."""
    import psycopg

    from knowledge_assistant.chats.store import conninfo
    from knowledge_assistant.config import ServicesSettings

    address = conninfo(ServicesSettings())
    try:
        psycopg.connect(address).close()
    except psycopg.Error as error:
        pytest.skip(f"Postgres is not running (docker compose up -d): {error}")
    return address


@pytest.fixture
def new_database(postgres_admin):
    """`new_database()` creates an empty database and returns its name; every one is dropped after the test."""
    import uuid

    import psycopg
    from psycopg import sql

    created: list[str] = []

    def create() -> str:
        name = f"ka_test_{uuid.uuid4().hex[:12]}"
        with psycopg.connect(postgres_admin, autocommit=True) as connection:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(name)))
        created.append(name)
        return name

    yield create

    with psycopg.connect(postgres_admin, autocommit=True) as connection:
        for name in created:
            connection.execute(sql.SQL("DROP DATABASE IF EXISTS {} WITH (FORCE)").format(sql.Identifier(name)))


@pytest.fixture
def chat_settings(new_database, monkeypatch):
    """Settings that point at a new empty database and at the real migrations folder (also through the environment, for the CLI)."""
    from pathlib import Path

    from knowledge_assistant.config import load_settings

    monkeypatch.setenv("KA_SERVICES__POSTGRES_DATABASE", new_database())
    monkeypatch.setenv("KA_CHATS__MIGRATIONS_DIR", str(Path(__file__).parent.parent / "migrations"))
    return load_settings()


@pytest.fixture
def chat_store(chat_settings):
    from knowledge_assistant.chats import open_store

    return open_store(chat_settings)
