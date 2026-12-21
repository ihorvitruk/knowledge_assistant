import json
from pathlib import Path

import pytest

from knowledge_assistant.checks import (
    check_books,
    check_gemini,
    check_index,
    check_kiwix,
    check_model_files,
    check_ollama,
    check_postgres,
    check_qdrant,
    check_schema,
    check_tracing,
    check_ui,
    run_checks,
)
from knowledge_assistant.config import Settings

QDRANT_ROOT = json.dumps({"title": "qdrant - vector search engine", "version": "1.20.2"})


def kiwix_feed(total: int) -> str:
    return (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<feed xmlns="http://www.w3.org/2005/Atom"'
        ' xmlns:opensearch="http://a9.com/-/spec/opensearch/1.1/">'
        f"<opensearch:totalResults>{total}</opensearch:totalResults>"
        "</feed>"
    )


def make_zim_files(count: int) -> None:
    """Create empty files named like ZIM files in the default library folder."""
    zim_dir = Path("library/zim")
    zim_dir.mkdir(parents=True)
    for number in range(count):
        (zim_dir / f"file{number}.zim").touch()


def settings_for(**services) -> Settings:
    return Settings(services=services)


# --- Qdrant ---------------------------------------------------------------


def test_qdrant_is_ok_when_it_answers_and_is_ready(serve):
    url = serve({"/": (200, QDRANT_ROOT), "/readyz": (200, "all shards are ready")})

    result = check_qdrant(settings_for(qdrant_url=url))

    assert result.ok
    assert result.name == "qdrant"
    assert "1.20.2" in result.detail


def test_qdrant_that_is_down_fails_with_a_hint(free_port):
    result = check_qdrant(settings_for(qdrant_url=f"http://127.0.0.1:{free_port}"))

    assert not result.ok
    assert "no answer" in result.detail
    assert "docker compose up -d" in result.hint


def test_qdrant_that_is_not_ready_fails(serve):
    url = serve({"/": (200, QDRANT_ROOT), "/readyz": (503, "not ready")})

    result = check_qdrant(settings_for(qdrant_url=url))

    assert not result.ok
    assert "not ready" in result.detail


def test_something_else_on_the_qdrant_port_is_not_qdrant(serve):
    url = serve({"/": (200, json.dumps({"title": "some other service"}))})

    result = check_qdrant(settings_for(qdrant_url=url))

    assert not result.ok
    assert "not Qdrant" in result.detail


# --- Kiwix ----------------------------------------------------------------


def test_kiwix_is_ok_when_it_serves_every_zim_file(serve):
    make_zim_files(3)
    url = serve({"/catalog/v2/entries": (200, kiwix_feed(3))})

    result = check_kiwix(settings_for(kiwix_url=url))

    assert result.ok
    assert result.name == "kiwix"
    assert "3 ZIM files" in result.detail


def test_kiwix_that_serves_fewer_files_than_the_folder_holds_fails(serve):
    make_zim_files(3)
    url = serve({"/catalog/v2/entries": (200, kiwix_feed(2))})

    result = check_kiwix(settings_for(kiwix_url=url))

    assert not result.ok
    assert "serves 2" in result.detail and "3" in result.detail
    assert "docker compose restart kiwix" in result.hint


def test_kiwix_with_no_zim_files_at_all_fails(serve):
    make_zim_files(0)
    url = serve({"/catalog/v2/entries": (200, kiwix_feed(0))})

    result = check_kiwix(settings_for(kiwix_url=url))

    assert not result.ok
    assert "library/zim" in result.hint


def test_kiwix_that_is_down_fails_with_a_hint(free_port):
    make_zim_files(1)

    result = check_kiwix(settings_for(kiwix_url=f"http://127.0.0.1:{free_port}"))

    assert not result.ok
    assert "no answer" in result.detail
    assert "docker compose up -d" in result.hint


# --- Postgres -------------------------------------------------------------


def test_postgres_that_is_down_fails_with_a_hint(free_port):
    result = check_postgres(settings_for(postgres_host="127.0.0.1", postgres_port=free_port))

    assert not result.ok
    assert result.name == "postgres"
    assert "docker compose up -d" in result.hint


def test_the_postgres_password_never_appears_in_the_result(free_port):
    result = check_postgres(
        settings_for(
            postgres_host="127.0.0.1",
            postgres_port=free_port,
            postgres_password="s3cret-pw",
        )
    )

    assert "s3cret-pw" not in result.detail
    assert "s3cret-pw" not in result.hint


# --- All together ---------------------------------------------------------


def test_run_checks_reports_every_service_in_order(free_port):
    down = f"http://127.0.0.1:{free_port}"
    settings = Settings(
        services={"qdrant_url": down, "kiwix_url": down, "postgres_host": "127.0.0.1", "postgres_port": free_port},
        ollama={"base_url": f"{down}/v1"},
    )

    results = run_checks(settings)

    assert [result.name for result in results] == [
        "qdrant", "kiwix", "postgres", "ollama", "gemini", "models", "books", "index", "schema", "ui",
    ]
    # Gemini is optional: with no key it is a note, not a failure
    assert all(not result.ok and result.hint for result in results if result.name != "gemini")


# --- Ollama ---------------------------------------------------------------


def tags(*names: str) -> str:
    return json.dumps({"models": [{"name": name} for name in names]})


def ollama_settings(url: str, **llm) -> Settings:
    return Settings(ollama={"base_url": f"{url}/v1"}, llm=llm)


def test_ollama_is_ok_when_the_answer_model_is_installed(serve):
    url = serve({"/api/tags": (200, tags("ornith:35b", "other:1b"))})

    result = check_ollama(ollama_settings(url, answer_model="ornith:35b"))

    assert result.ok
    assert "ornith:35b" in result.detail


def test_ollama_accepts_a_name_without_the_latest_tag(serve):
    url = serve({"/api/tags": (200, tags("tiny:latest"))})

    assert check_ollama(ollama_settings(url, answer_model="tiny")).ok


def test_ollama_that_is_down_says_how_to_start_it(free_port):
    result = check_ollama(ollama_settings(f"http://127.0.0.1:{free_port}"))

    assert not result.ok
    assert "ollama serve" in result.hint


def test_ollama_without_the_model_says_which_to_pull(serve):
    url = serve({"/api/tags": (200, tags("other:1b"))})

    result = check_ollama(ollama_settings(url, answer_model="ornith:35b"))

    assert not result.ok
    assert "ornith:35b is not installed" in result.detail
    assert result.hint == "ollama pull ornith:35b"


def test_ollama_checks_the_keywords_model_when_one_is_set(serve):
    url = serve({"/api/tags": (200, tags("ornith:35b"))})

    result = check_ollama(ollama_settings(url, answer_model="ornith:35b", keywords_model="small:3b"))

    assert not result.ok
    assert "small:3b" in result.detail
    assert "ornith" not in result.hint


# --- model files ----------------------------------------------------------


def put_files(folder: str, *names: str) -> None:
    from pathlib import Path

    path = Path("models") / folder
    path.mkdir(parents=True, exist_ok=True)
    for name in names:
        (path / name).write_text("x")


COMPLETE_EMBEDDING = ("config.json", "tokenizer.json", "sparse_linear.pt", "pytorch_model.bin")
COMPLETE_RERANKER = ("config.json", "tokenizer.json", "model.safetensors")


def test_model_files_are_ok_when_both_folders_are_complete():
    put_files("bge-m3", *COMPLETE_EMBEDDING)
    put_files("bge-reranker-v2-m3", *COMPLETE_RERANKER)

    assert check_model_files(Settings()).ok


def test_the_embedding_weights_may_be_safetensors():
    put_files("bge-m3", "config.json", "tokenizer.json", "sparse_linear.pt", "model.safetensors")
    put_files("bge-reranker-v2-m3", *COMPLETE_RERANKER)

    assert check_model_files(Settings()).ok


def test_missing_model_files_are_named_with_their_folder():
    put_files("bge-m3", "config.json", "tokenizer.json")

    result = check_model_files(Settings())

    assert not result.ok
    assert "sparse_linear.pt" in result.detail
    assert "pytorch_model.bin" in result.detail
    assert "bge-reranker-v2-m3" in result.detail
    assert "README" in result.hint


# --- books ----------------------------------------------------------------


def test_books_fail_when_the_folder_is_missing_or_empty():
    result = check_books(Settings())

    assert not result.ok
    assert "library/books" in result.detail

    from pathlib import Path

    Path("library/books").mkdir(parents=True)
    Path("library/books/notes.md").write_text("not a book")
    assert not check_books(Settings()).ok


def test_books_count_the_readable_files():
    from pathlib import Path

    Path("library/books/sub").mkdir(parents=True)
    Path("library/books/a.pdf").write_text("x")
    Path("library/books/sub/b.EPUB").write_text("x")

    result = check_books(Settings())

    assert result.ok
    assert "2 book files" in result.detail


# --- the index ------------------------------------------------------------


def test_index_is_ok_when_the_collection_has_passages(fake_qdrant):
    server = fake_qdrant()
    server.collections["books"] = {"config": {}, "points": {n: {"payload": {}} for n in range(3)}}

    result = check_index(settings_for(qdrant_url=server.url))

    assert result.ok
    assert "3 passages" in result.detail


def test_index_fails_when_the_collection_is_missing(fake_qdrant):
    server = fake_qdrant()

    result = check_index(settings_for(qdrant_url=server.url))

    assert not result.ok
    assert "knowledge_assistant index" in result.hint


def test_index_fails_when_qdrant_is_down(free_port):
    result = check_index(settings_for(qdrant_url=f"http://127.0.0.1:{free_port}"))

    assert not result.ok
    assert "docker compose up -d" in result.hint


# --- the chat database ----------------------------------------------------


def test_schema_is_ok_after_the_migrations_are_applied(chat_store, chat_settings):
    result = check_schema(chat_settings)

    assert result.ok
    assert "3 migrations" in result.detail


def test_schema_names_the_migrations_that_are_not_applied(chat_settings):
    result = check_schema(chat_settings)

    assert not result.ok
    assert "0001_chats.sql" in result.detail
    assert "chats migrate" in result.hint


def test_schema_fails_when_the_database_is_down(free_port):
    result = check_schema(
        Settings(
            services={"postgres_host": "127.0.0.1", "postgres_port": free_port},
            chats={"migrations_dir": Path(__file__).parent.parent / "migrations"},
        )
    )

    assert not result.ok
    assert "docker compose up -d" in result.hint


def test_schema_fails_when_the_migrations_folder_is_missing():
    result = check_schema(Settings())

    assert not result.ok
    assert "project root" in result.hint


# --- the chat page --------------------------------------------------------


def test_ui_fails_until_it_is_built_and_passes_after():
    result = check_ui(Settings())

    assert not result.ok
    assert "npm run build" in result.hint

    from pathlib import Path

    Path("ui/dist").mkdir(parents=True)
    Path("ui/dist/index.html").write_text("<html></html>")
    assert check_ui(Settings()).ok


# --- tracing --------------------------------------------------------------


def test_tracing_is_not_checked_while_it_is_off():
    assert check_tracing(Settings()) is None


def test_tracing_on_checks_langfuse(serve, free_port):
    up = serve({"/api/public/health": (200, json.dumps({"status": "OK", "version": "4.98.0"}))})

    assert check_tracing(Settings(tracing={"enabled": True, "url": up})).ok

    result = check_tracing(Settings(tracing={"enabled": True, "url": f"http://127.0.0.1:{free_port}"}))
    assert not result.ok
    assert "--profile tracing" in result.hint


@pytest.mark.parametrize("enabled", [False, True])
def test_run_checks_adds_tracing_only_when_it_is_on(free_port, enabled):
    results = run_checks(
        Settings(
            tracing={"enabled": enabled, "url": f"http://127.0.0.1:{free_port}"},
            ollama={"base_url": f"http://127.0.0.1:{free_port}/v1"},
        )
    )

    assert ("tracing" in [result.name for result in results]) == enabled


# --- Gemini ---------------------------------------------------------------

GEMINI_KEY = "AIza-check-key-0123456789"


def gemini_settings(base_url: str, key: str | None = GEMINI_KEY, **llm) -> Settings:
    gemini = {"base_url": base_url}
    if key is not None:
        gemini["api_key"] = key
    return Settings(llm={"answer_model": "gemini-test", **llm}, gemini=gemini)


def test_gemini_without_a_key_is_a_note_while_nothing_uses_it(free_port):
    result = check_gemini(gemini_settings(f"http://127.0.0.1:{free_port}", key=None))

    assert result.ok
    assert "no Gemini key" in result.detail
    assert "optional" in result.detail
    assert "secrets.toml" in result.detail  # an ok line prints no hint, so the detail names the file


def test_gemini_without_a_key_fails_when_it_is_the_answer_provider(free_port):
    result = check_gemini(gemini_settings(f"http://127.0.0.1:{free_port}", key=None, provider="gemini"))

    assert not result.ok
    assert "secrets.toml" in result.hint
    assert "KA_GEMINI__API_KEY" in result.hint


def test_gemini_with_an_accepted_key_is_ready(serve):
    body = json.dumps({"object": "list", "data": [{"id": "models/gemini-a"}, {"id": "models/gemini-b"}]})
    base = serve({"/models": (200, body)})

    result = check_gemini(gemini_settings(base))

    assert result.ok
    assert "accepted the key" in result.detail
    assert "2 models" in result.detail


@pytest.mark.parametrize("status", [400, 401, 403])
def test_gemini_with_a_refused_key_fails_even_when_optional(serve, status):
    base = serve({"/models": (status, json.dumps([{"error": {"message": "API key not valid"}}]))})

    result = check_gemini(gemini_settings(base))

    assert not result.ok
    assert str(status) in result.detail
    assert "secrets.toml" in result.hint


def test_gemini_that_is_unreachable_is_a_note_unless_it_is_needed(free_port):
    down = f"http://127.0.0.1:{free_port}"

    optional = check_gemini(gemini_settings(down))
    needed = check_gemini(gemini_settings(down, provider="gemini"))

    assert optional.ok and "not verified" in optional.detail
    assert not needed.ok and needed.hint


def test_gemini_result_never_holds_the_key(serve, free_port):
    base = serve({"/models": (403, "denied")})
    results = [
        check_gemini(gemini_settings(base)),
        check_gemini(gemini_settings(f"http://127.0.0.1:{free_port}")),
        check_gemini(gemini_settings(base, provider="gemini")),
    ]

    for result in results:
        assert GEMINI_KEY not in result.detail
        assert GEMINI_KEY not in result.hint


def test_gemini_needed_checks_that_google_lists_the_configured_model(serve):
    body = json.dumps({"object": "list", "data": [{"id": "models/gemini-test"}, {"id": "models/gemini-other"}]})
    base = serve({"/models": (200, body)})

    listed = check_gemini(gemini_settings(base, provider="gemini"))
    typo = check_gemini(Settings(llm={"provider": "gemini", "answer_model": "gemini-tset"}, gemini={"base_url": base, "api_key": GEMINI_KEY}))

    assert listed.ok
    assert not typo.ok
    assert "gemini-tset" in typo.detail
    assert typo.hint
