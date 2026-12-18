"""`knowledge_assistant serve`: load everything once, then answer over HTTP (step 17)."""

import socket
import sys
from collections.abc import Callable

from knowledge_assistant.chats.store import ChatStoreError, open_store
from knowledge_assistant.config import Settings
from knowledge_assistant.llm import LLMError, load_model

EXIT_OK, EXIT_FAILED = 0, 1


def port_is_free(host: str, port: int) -> bool:
    family = socket.AF_INET6 if ":" in host else socket.AF_INET
    with socket.socket(family, socket.SOCK_STREAM) as probe:
        try:
            probe.bind((host, port))
        except OSError:
            return False
    return True


def serve(settings: Settings, load_search: Callable) -> int:
    """Open the chat store, load the models and the model's weights once, and listen on `[api] host:port`.

    `load_search(settings)` is `cli._load_search`: it returns (search, seconds) or None after printing why not.
    """
    import uvicorn

    from knowledge_assistant.api.app import create_app

    host, port = settings.api.host, settings.api.port
    if not port_is_free(host, port):
        print(
            f"knowledge_assistant: {host}:{port} is already in use. Find what holds it with: lsof -nP -iTCP:{port} -sTCP:LISTEN "
            "(or choose another port: KA_API__PORT=8001)",
            file=sys.stderr,
        )
        return EXIT_FAILED
    try:
        store = open_store(settings)
    except ChatStoreError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    loaded = load_search(settings)
    if loaded is None:
        return EXIT_FAILED
    search, model_seconds = loaded
    print(f"models loaded in {model_seconds:.1f} s", file=sys.stderr)

    # The first question should not pay for loading the answer model into memory (step 10: about 18 s).
    # A provider that cannot load a model (an online one) has nothing to warm up.
    model = settings.llm.answer_model
    try:
        seconds = load_model(settings, model)
        if seconds is not None:
            print(f"answer model '{model}' loaded in {seconds:.1f} s", file=sys.stderr)
    except LLMError as error:
        print(f"knowledge_assistant: warning: {error}", file=sys.stderr)

    print(f"listening on http://{host}:{port} (API description at /docs); stop with Ctrl+C", file=sys.stderr)
    uvicorn.run(create_app(settings, search, store), host=host, port=port, log_level="warning")
    return EXIT_OK
