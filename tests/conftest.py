import os
import socket
import threading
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
        threading.Thread(target=server.serve_forever, daemon=True).start()
        servers.append(server)
        return f"http://127.0.0.1:{server.server_port}"

    yield start

    for server in servers:
        server.shutdown()
        server.server_close()
