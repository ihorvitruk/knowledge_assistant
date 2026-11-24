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


def test_config_hides_the_postgres_password(capsys):
    assert main(["config"]) == 0

    out = capsys.readouterr().out
    assert "services.postgres_password = **********" in out
    assert "services.postgres_password = knowledge_assistant" not in out


def point_services_at_closed_ports(monkeypatch, port: int) -> None:
    """Make every service address point at a port where nothing listens."""
    monkeypatch.setenv("KA_SERVICES__QDRANT_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("KA_SERVICES__KIWIX_URL", f"http://127.0.0.1:{port}")
    monkeypatch.setenv("KA_SERVICES__POSTGRES_HOST", "127.0.0.1")
    monkeypatch.setenv("KA_SERVICES__POSTGRES_PORT", str(port))


def test_check_fails_and_says_what_to_do_when_the_services_are_down(
    capsys, monkeypatch, free_port
):
    point_services_at_closed_ports(monkeypatch, free_port)

    assert main(["check"]) == 1

    out = capsys.readouterr().out
    for name in ("qdrant", "kiwix", "postgres"):
        assert f"FAIL  {name}" in out
    assert "docker compose up -d" in out


def test_check_exits_zero_when_every_check_passes(capsys, monkeypatch):
    from knowledge_assistant import cli
    from knowledge_assistant.checks import CheckResult

    monkeypatch.setattr(
        cli,
        "run_checks",
        lambda settings: [CheckResult("qdrant", True, "Qdrant 1.20.2 ready")],
    )

    assert main(["check"]) == 0

    assert "ok    qdrant" in capsys.readouterr().out


def test_check_stops_with_a_clear_message_on_a_bad_config(capsys):
    Path("config.toml").write_text('[services]\nqdrant_ulr = "x"\n')

    assert main(["check"]) == 2

    assert "services.qdrant_ulr" in capsys.readouterr().err


def test_running_without_a_command_shows_help(capsys):
    assert main([]) == 2

    assert "usage: knowledge_assistant" in capsys.readouterr().err
