from pathlib import Path

import pytest
from pydantic import ValidationError

from knowledge_assistant.config import load_settings


def test_defaults_work_without_a_config_file():
    settings = load_settings()

    assert settings.library.books_dir == Path("library/books")
    assert settings.library.zim_dir == Path("library/zim")
    assert settings.ollama.base_url == "http://localhost:11434/v1"
    assert settings.ollama.answer_model == "qwen3.8:27b"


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
