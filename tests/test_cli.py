from importlib.metadata import version
from pathlib import Path

import pytest

from knowledge_assistant.cli import main


def test_version_prints_the_package_version(capsys):
    with pytest.raises(SystemExit) as stop:
        main(["--version"])

    assert stop.value.code == 0
    assert capsys.readouterr().out.strip() == f"knowledge_assistant {version('knowledge-assistant')}"


def test_config_prints_every_setting(capsys):
    assert main(["config"]) == 0

    out = capsys.readouterr().out
    assert "ollama.answer_model = qwen3.8:27b" in out
    assert "ollama.base_url = http://localhost:11434/v1" in out
    assert "library.books_dir = library/books" in out
    assert "library.zim_dir = library/zim" in out


def test_config_shows_a_value_from_the_file(capsys):
    Path("config.toml").write_text('[ollama]\nanswer_model = "gemma4:31b"\n')

    assert main(["config"]) == 0

    assert "ollama.answer_model = gemma4:31b" in capsys.readouterr().out


def test_a_bad_config_stops_with_a_clear_message(capsys):
    Path("config.toml").write_text('[ollama]\nanswer_modle = "x"\n')

    assert main(["config"]) == 2

    err = capsys.readouterr().err
    assert "config.toml" in err
    assert "ollama.answer_modle" in err


def test_running_without_a_command_shows_help(capsys):
    assert main([]) == 2

    assert "usage: knowledge_assistant" in capsys.readouterr().err
