from pathlib import Path

import pytest
from pydantic import ValidationError

from knowledge_assistant.config import load_settings


def test_defaults_work_without_a_config_file():
    settings = load_settings()

    assert settings.library.books_dir == Path("library/books")
    assert settings.library.zim_dir == Path("library/zim")
    assert settings.library.catalog == Path("library/catalog.toml")
    assert settings.ollama.base_url == "http://localhost:11434/v1"
    assert settings.ollama.answer_model == "ornith:35b"
    assert settings.ollama.timeout_seconds == 600
    assert settings.passages.target_tokens == 400
    assert settings.passages.overlap_tokens == 50
    assert settings.passages.min_tokens == 100
    assert settings.models.dir == Path("models")
    assert settings.models.embedding == "bge-m3"
    assert settings.models.device == "auto"
    assert settings.models.batch_size == 16
    assert settings.models.max_length == 1024
    assert settings.services.qdrant_url == "http://localhost:6333"
    assert settings.services.kiwix_url == "http://localhost:8080"
    assert settings.services.postgres_host == "localhost"
    assert settings.services.postgres_port == 5432


def test_the_postgres_password_is_a_secret_that_prints_as_stars(monkeypatch):
    monkeypatch.setenv("KA_SERVICES__POSTGRES_PASSWORD", "s3cret-pw")
    settings = load_settings()

    assert settings.services.postgres_password.get_secret_value() == "s3cret-pw"
    assert str(settings.services.postgres_password) == "**********"
    assert "s3cret-pw" not in repr(settings)


def test_values_come_from_config_toml():
    Path("config.toml").write_text(
        '[ollama]\nanswer_model = "gemma4:31b"\n\n[library]\nbooks_dir = "my-books"\n'
    )

    settings = load_settings()

    assert settings.ollama.answer_model == "gemma4:31b"
    assert settings.library.books_dir == Path("my-books")
    # A setting that the file does not mention keeps its default.
    assert settings.library.zim_dir == Path("library/zim")


def test_environment_overrides_the_file(monkeypatch):
    Path("config.toml").write_text('[ollama]\nanswer_model = "from-file"\n')
    monkeypatch.setenv("KA_OLLAMA__ANSWER_MODEL", "from-environment")

    assert load_settings().ollama.answer_model == "from-environment"


def test_a_value_of_the_wrong_type_is_an_error():
    Path("config.toml").write_text("[ollama]\nanswer_model = 42\n")

    with pytest.raises(ValidationError, match="answer_model"):
        load_settings()


def test_an_unknown_key_is_an_error():
    # A typo must not be silently ignored.
    Path("config.toml").write_text('[ollama]\nanswer_modle = "gemma4:31b"\n')

    with pytest.raises(ValidationError, match="answer_modle"):
        load_settings()


def test_an_unknown_section_is_an_error():
    Path("config.toml").write_text('[olama]\nbase_url = "http://localhost:1"\n')

    with pytest.raises(ValidationError, match="olama"):
        load_settings()


def test_the_example_file_matches_the_defaults():
    # config.example.toml documents every setting with its default value, so
    # loading it must give exactly the defaults.
    defaults = load_settings()  # the test folder has no config.toml yet
    example = Path(__file__).parent.parent / "config.example.toml"
    Path("config.toml").write_text(example.read_text())

    assert load_settings() == defaults


def test_the_settings_of_step_10_have_the_values_of_adr_0005():
    settings = load_settings()

    assert settings.models.reranker == "bge-reranker-v2-m3"
    assert settings.models.rerank_max_length == 512
    assert (settings.wiki.passages_per_article, settings.wiki.max_embedded) == (20, 150)
    assert (settings.search.candidates, settings.wiki.passages, settings.search.top) == (30, 30, 8)


def test_the_api_listens_on_this_laptop_by_default():
    assert (load_settings().api.host, load_settings().api.port) == ("127.0.0.1", 8000)


@pytest.mark.parametrize("host", ["0.0.0.0", "192.168.1.5", "example.com", ""])
def test_the_api_refuses_to_listen_on_the_network(monkeypatch, host):
    monkeypatch.setenv("KA_API__HOST", host)

    with pytest.raises(ValidationError, match="never opened to the network"):
        load_settings()


@pytest.mark.parametrize("host", ["localhost", "::1"])
def test_the_api_accepts_the_other_names_of_this_laptop(monkeypatch, host):
    monkeypatch.setenv("KA_API__HOST", host)

    assert load_settings().api.host == host


def test_the_port_of_the_api_comes_from_the_environment(monkeypatch):
    monkeypatch.setenv("KA_API__PORT", "8123")

    assert load_settings().api.port == 8123


def test_the_built_ui_is_looked_for_in_ui_dist_by_default():
    assert str(load_settings().api.ui_dir) == "ui/dist"
