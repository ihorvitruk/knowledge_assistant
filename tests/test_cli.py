import shutil
from importlib.metadata import version
from pathlib import Path

import pytest
from builders import make_tiny_embedding_model, make_tokenizer
from conftest import chat_chunk, usage_chunk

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


# --- ask ---------------------------------------------------------------------


def use_ollama(monkeypatch, server) -> None:
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", server.base_url)
    monkeypatch.setenv("KA_OLLAMA__ANSWER_MODEL", "test-model")


LOADED_MODEL = {
    "name": "test-model",
    "size": 18_492_894_936,
    "size_vram": 18_492_894_936,
    "context_length": 98304,
    "runner": "mlx",
}


def test_ask_prints_only_the_answer_on_stdout_and_the_numbers_on_stderr(
    capsys, monkeypatch, fake_ollama
):
    server = fake_ollama(
        chunks=[chat_chunk("Hello"), chat_chunk(" there"), usage_chunk(5, 2)],
        loaded=[LOADED_MODEL],
    )
    use_ollama(monkeypatch, server)

    assert main(["ask", "--no-search", "Say hello."]) == 0

    captured = capsys.readouterr()
    assert captured.out == "Hello there\n"
    assert "test-model" in captured.err
    assert "time to first token" in captured.err
    assert "tokens/s" in captured.err
    assert "18.5 GB" in captured.err


def test_ask_sends_the_question_to_the_model(capsys, monkeypatch, fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(5, 1)])
    use_ollama(monkeypatch, server)

    main(["ask", "--no-search", "What is a token?"])

    (body,) = server.requests
    assert body["messages"] == [{"role": "user", "content": "What is a token?"}]
    assert "reasoning_effort" not in body


def test_ask_passes_the_thinking_level_on(capsys, monkeypatch, fake_ollama):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(5, 1)])
    use_ollama(monkeypatch, server)

    main(["ask", "--no-search", "--thinking", "none", "Say hello."])

    assert server.requests[0]["reasoning_effort"] == "none"


def test_ask_without_no_search_explains_that_search_comes_later(capsys):
    assert main(["ask", "Say hello."]) == 2

    err = capsys.readouterr().err
    assert "--no-search" in err
    assert "steps 3 to 10" in err


def test_ask_reports_an_ollama_that_is_not_running(capsys, monkeypatch, free_port):
    monkeypatch.setenv("KA_OLLAMA__BASE_URL", f"http://127.0.0.1:{free_port}/v1")

    assert main(["ask", "--no-search", "Say hello."]) == 1

    captured = capsys.readouterr()
    assert captured.out == ""
    assert "Ollama" in captured.err


def test_ask_still_prints_the_numbers_when_memory_is_not_reported(
    capsys, monkeypatch, fake_ollama
):
    server = fake_ollama(chunks=[chat_chunk("Hi"), usage_chunk(5, 1)], loaded=[])
    use_ollama(monkeypatch, server)

    assert main(["ask", "--no-search", "Say hello."]) == 0

    assert "memory" in capsys.readouterr().err


# --- books -------------------------------------------------------------------

SAMPLE_EPUB = Path(__file__).parent / "fixtures" / "sample.epub"


def make_library() -> None:
    """A books folder with two readable books and one broken PDF."""
    books = Path("library/books")
    (books / "sub").mkdir(parents=True)
    (books / "notes.txt").write_text("Boil the water.\nLet it cool.\n")
    shutil.copy(SAMPLE_EPUB, books / "sub" / "sample.epub")
    (books / "sub" / "broken.pdf").write_bytes(b"not a pdf")
    (books / ".gitkeep").touch()


def test_books_dry_run_lists_each_book_and_each_skipped_file(capsys):
    make_library()

    assert main(["books", "--dry-run"]) == 0

    out = capsys.readouterr().out
    assert "notes.txt" in out
    assert "sub/sample.epub" in out
    assert "SKIP" in out and "sub/broken.pdf" in out
    assert "not a valid PDF" in out
    assert ".gitkeep" not in out


def test_books_dry_run_shows_the_size_of_each_book(capsys):
    make_library()

    main(["books", "--dry-run"])

    lines = capsys.readouterr().out.splitlines()
    notes = next(line for line in lines if line.endswith("notes.txt"))
    assert notes.startswith("ok")
    assert "txt" in notes
    assert "28" in notes  # the text is 28 characters long


def test_books_dry_run_ends_with_totals(capsys):
    make_library()

    main(["books", "--dry-run"])

    out = capsys.readouterr().out
    assert "2 books read, 1 skipped" in out
    assert "characters" in out and "passages" in out


def test_books_dry_run_in_an_empty_folder_says_so(capsys):
    Path("library/books").mkdir(parents=True)

    assert main(["books", "--dry-run"]) == 0

    assert "no books" in capsys.readouterr().out


def test_books_in_a_missing_folder_fails_with_the_folder_name(capsys):
    assert main(["books", "--dry-run"]) == 1

    err = capsys.readouterr().err
    assert "library/books" in err and "does not exist" in err


def test_books_uses_the_folder_from_the_settings(capsys):
    Path("my-books").mkdir()
    Path("my-books/a.txt").write_text("hello")
    Path("config.toml").write_text('[library]\nbooks_dir = "my-books"\n')

    assert main(["books", "--dry-run"]) == 0

    assert "a.txt" in capsys.readouterr().out


def test_books_without_dry_run_explains_that_indexing_comes_later(capsys):
    assert main(["books"]) == 2

    err = capsys.readouterr().err
    assert "--dry-run" in err and "step 6" in err


# --- passages ----------------------------------------------------------------


def sentences(count: int, length: int = 10) -> str:
    return " ".join(" ".join([f"S{i}"] + ["w"] * (length - 2) + ["end."]) for i in range(count))


def make_passage_library(monkeypatch, target: int = 60) -> None:
    """A library with one book of 12 sentences and a tiny tokenizer; small passages."""
    make_tokenizer(Path("models/bge-m3/tokenizer.json"))
    Path("library/books").mkdir(parents=True)
    Path("library/books/notes.txt").write_text(sentences(12))
    monkeypatch.setenv("KA_PASSAGES__TARGET_TOKENS", str(target))
    monkeypatch.setenv("KA_PASSAGES__OVERLAP_TOKENS", "10")
    monkeypatch.setenv("KA_PASSAGES__MIN_TOKENS", "10")


def test_passages_reports_each_book_and_the_totals(capsys, monkeypatch):
    make_passage_library(monkeypatch)

    assert main(["passages"]) == 0

    out = capsys.readouterr().out
    assert "notes.txt" in out
    assert "1 book" in out and "passages" in out
    assert "median" in out and "max" in out


def test_passages_show_prints_samples_with_a_citation(capsys, monkeypatch):
    make_passage_library(monkeypatch)
    Path("library/books/notes.txt").write_text(sentences(12))

    assert main(["passages", "--show", "1"]) == 0

    out = capsys.readouterr().out
    assert "cite as:" in out and '"notes"' in out
    assert "--- passage 2 of 3" in out  # one sample, taken from the middle
    assert out.rstrip().endswith("end.")


def test_passages_of_one_file(capsys, monkeypatch):
    make_passage_library(monkeypatch)
    Path("library/books/other.txt").write_text(sentences(3))

    assert main(["passages", "library/books/notes.txt"]) == 0

    out = capsys.readouterr().out
    assert "notes.txt" in out and "other.txt" not in out


def test_passages_without_the_tokenizer_says_how_to_get_it(capsys):
    Path("library/books").mkdir(parents=True)
    Path("library/books/notes.txt").write_text("Hello there.")

    assert main(["passages"]) == 1

    err = capsys.readouterr().err
    assert "tokenizer" in err and "models/bge-m3/tokenizer.json" in err and "curl" in err


def test_passages_in_a_missing_folder_fails_with_the_folder_name(capsys, monkeypatch):
    make_tokenizer(Path("models/bge-m3/tokenizer.json"))

    assert main(["passages"]) == 1

    assert "does not exist" in capsys.readouterr().err


def test_passages_lists_the_files_it_could_not_read(capsys, monkeypatch):
    make_passage_library(monkeypatch)
    Path("library/books/broken.pdf").write_bytes(b"not a pdf")

    assert main(["passages"]) == 0

    out = capsys.readouterr().out
    assert "1 skipped" in out


def test_passages_stops_on_settings_that_do_not_fit_together(capsys, monkeypatch):
    monkeypatch.setenv("KA_PASSAGES__TARGET_TOKENS", "100")
    monkeypatch.setenv("KA_PASSAGES__OVERLAP_TOKENS", "100")

    assert main(["passages"]) == 2

    assert "overlap" in capsys.readouterr().err


# --- embed -------------------------------------------------------------------


def use_tiny_model(monkeypatch) -> None:
    """A random model of the same shape as bge-m3 in models/bge-m3, run on the processor."""
    make_tiny_embedding_model(Path("models/bge-m3"))
    monkeypatch.setenv("KA_MODELS__DEVICE", "cpu")


def test_embed_describes_each_text_and_compares_them(capsys, monkeypatch):
    use_tiny_model(monkeypatch)

    assert main(["embed", "boil water", "fire and snow"]) == 0

    out = capsys.readouterr().out
    assert 'model: models/bge-m3 on cpu' in out
    assert '[1] "boil water"  (4 tokens)' in out  # two words and the start and end tokens
    assert "dense:  16 numbers, length 1.000" in out
    assert "dense similarity" in out and "exact-word score" in out
    first_row = next(line for line in out.splitlines() if line.startswith("[1]") and "1.000" in line)
    assert first_row.split()[1] == "1.000"  # a text is the same as itself


def test_embed_names_the_heaviest_words_of_the_sparse_vector(capsys, monkeypatch):
    use_tiny_model(monkeypatch)

    main(["embed", "boil water river"])

    out = capsys.readouterr().out
    assert "3 words have a weight" in out
    assert "boil" in out and "water" in out and "river" in out


def test_embed_of_one_text_has_nothing_to_compare(capsys, monkeypatch):
    use_tiny_model(monkeypatch)

    assert main(["embed", "boil water"]) == 0

    assert "dense similarity" not in capsys.readouterr().out


def test_embed_without_the_model_says_how_to_get_it(capsys):
    assert main(["embed", "boil water"]) == 1

    err = capsys.readouterr().err
    assert "models/bge-m3" in err and "curl" in err


def test_embed_without_anything_to_embed_explains(capsys, monkeypatch):
    use_tiny_model(monkeypatch)

    assert main(["embed"]) == 2

    assert "--bench" in capsys.readouterr().err


def test_embed_refuses_an_unknown_device(capsys, monkeypatch):
    monkeypatch.setenv("KA_MODELS__DEVICE", "quantum")

    assert main(["embed", "boil water"]) == 2

    assert "device" in capsys.readouterr().err


def test_embed_bench_reports_the_speed_and_estimates_the_library(capsys, monkeypatch):
    use_tiny_model(monkeypatch)
    Path("library/books").mkdir(parents=True)
    Path("library/books/notes.txt").write_text(sentences(30))
    monkeypatch.setenv("KA_PASSAGES__TARGET_TOKENS", "60")
    monkeypatch.setenv("KA_PASSAGES__OVERLAP_TOKENS", "10")

    assert main(["embed", "--bench", "3"]) == 0

    out = capsys.readouterr().out
    assert "embedded 3 passages" in out
    assert "passages/s" in out and "tokens/s" in out
    assert "the whole library has" in out and "at this speed" in out


def test_embed_bench_without_a_library_fails_with_the_folder_name(capsys, monkeypatch):
    use_tiny_model(monkeypatch)

    assert main(["embed", "--bench", "3"]) == 1

    assert "does not exist" in capsys.readouterr().err


def test_running_without_a_command_shows_help(capsys):
    assert main([]) == 2

    assert "usage: knowledge_assistant" in capsys.readouterr().err
