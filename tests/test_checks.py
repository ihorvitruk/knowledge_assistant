import json
from pathlib import Path

from knowledge_assistant.checks import (
    check_kiwix,
    check_postgres,
    check_qdrant,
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
    settings = settings_for(
        qdrant_url=down, kiwix_url=down, postgres_host="127.0.0.1", postgres_port=free_port
    )

    results = run_checks(settings)

    assert [result.name for result in results] == ["qdrant", "kiwix", "postgres"]
