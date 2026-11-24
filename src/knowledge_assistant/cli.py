"""The `knowledge_assistant` command-line tool. Later steps add their subcommands here."""

import argparse
import sys
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from importlib.metadata import version

from pydantic import BaseModel, ValidationError

from knowledge_assistant.books import Book, BookSkipped, LibraryError, SkippedFile, read_book, read_library
from knowledge_assistant.books import report as books_report
from knowledge_assistant.checks import run_checks
from knowledge_assistant.embeddings import Embedder, EmbedderMissing
from knowledge_assistant.embeddings import report as embeddings_report
from knowledge_assistant.config import CONFIG_FILE, Settings, load_settings
from knowledge_assistant.passages import TokenizerMissing, load_token_counter, make_passages, tokenizer_path
from knowledge_assistant.passages import report as passages_report
from knowledge_assistant.llm import LLMError, format_stats, loaded_model_info, stream_chat

EXIT_OK = 0
EXIT_FAILED = 1
EXIT_USAGE = 2


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="knowledge_assistant",
        description="Knowledge assistant: answers from my books and offline Wikipedia.",
    )
    parser.add_argument(
        "--version", action="version", version=f"knowledge_assistant {version('knowledge-assistant')}"
    )
    commands = parser.add_subparsers(dest="command", metavar="command")
    commands.add_parser("config", help="show the settings in effect")
    commands.add_parser("check", help="check that the services are running and ready")
    books = commands.add_parser("books", help="read the books in the library")
    books.add_argument(
        "--dry-run",
        action="store_true",
        help="read every book and report what was found, without indexing anything",
    )
    passages = commands.add_parser("passages", help="cut the books into passages and report them")
    passages.add_argument(
        "path",
        nargs="?",
        type=Path,
        help="one book file or a folder of books; by default every book in the library",
    )
    passages.add_argument(
        "--show", type=int, default=0, metavar="N", help="also print N sample passages"
    )
    embed = commands.add_parser("embed", help="turn texts into vectors and compare them")
    embed.add_argument("texts", nargs="*", help="the texts to embed and compare")
    embed.add_argument(
        "--bench",
        type=int,
        metavar="N",
        help="instead, embed N passages from the library and report speed and memory",
    )
    ask = commands.add_parser("ask", help="ask the model a question")
    ask.add_argument("question")
    ask.add_argument(
        "--no-search",
        action="store_true",
        help="answer from the model alone, without searching the books or Wikipedia",
    )
    ask.add_argument(
        "--thinking",
        metavar="LEVEL",
        help="how much the model thinks before it answers: none, low, medium, ... "
        "(the model's own default if left out)",
    )
    return parser


def flatten(model: BaseModel, prefix: str = "") -> Iterator[tuple[str, object]]:
    """Walk nested settings and yield ("section.name", value) pairs."""
    for name in type(model).model_fields:
        value = getattr(model, name)
        if isinstance(value, BaseModel):
            yield from flatten(value, f"{prefix}{name}.")
        else:
            yield f"{prefix}{name}", value


def read_settings() -> Settings | None:
    """Load the settings, or print what is wrong with them and return None."""
    try:
        return load_settings()
    except ValidationError as error:
        print(
            f"knowledge_assistant: the settings are not valid ({CONFIG_FILE} and KA_ environment variables):",
            file=sys.stderr,
        )
        for problem in error.errors():
            where = ".".join(str(part) for part in problem["loc"])
            print(f"  {where}: {problem['msg']}", file=sys.stderr)
        return None


def show_config() -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE

    for key, value in flatten(settings):
        print(f"{key} = {value}")
    return EXIT_OK


def check_setup() -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE

    results = run_checks(settings)
    for result in results:
        print(f"{'ok  ' if result.ok else 'FAIL'}  {result.name:<9} {result.detail}")
        if not result.ok and result.hint:
            print(f"      what to do: {result.hint}")
    return EXIT_OK if all(result.ok for result in results) else EXIT_FAILED


def list_books(dry_run: bool) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if not dry_run:
        print(
            "knowledge_assistant: indexing the books is built in step 6; for now use --dry-run",
            file=sys.stderr,
        )
        return EXIT_USAGE

    root = settings.library.books_dir
    started = time.perf_counter()
    books: list[Book] = []
    skipped: list[SkippedFile] = []
    try:
        results = read_library(root)
        print(books_report.header())
        for item in results:
            if isinstance(item, Book):
                books.append(item)
                print(books_report.book_line(root, item), flush=True)
            else:
                skipped.append(item)
                for line in books_report.skipped_lines(root, item):
                    print(line, flush=True)
    except LibraryError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED

    if not books and not skipped:
        print(f"no books found in {root}; put PDF, EPUB, DOCX or TXT files there")
        return EXIT_OK

    print()
    for line in books_report.summary_lines(books, skipped, time.perf_counter() - started):
        print(line)
    return EXIT_OK


def cut_passages(path: Path | None, show: int) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE

    try:
        count_tokens = load_token_counter(
            tokenizer_path(settings.models.dir, settings.models.embedding)
        )
    except TokenizerMissing as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED

    started = time.perf_counter()
    try:
        if path is not None and path.is_file():
            root = path.parent
            try:
                results = iter([read_book(path)])
            except BookSkipped as skipped:
                results = iter([SkippedFile(path, str(skipped))])
        else:
            root = path or settings.library.books_dir
            results = read_library(root)
    except LibraryError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED

    print(passages_report.header())
    all_passages = []
    books = skipped_count = removed_lines = 0
    for item in results:
        if isinstance(item, Book):
            made = make_passages(item, count_tokens, settings.passages)
            all_passages.extend(made)
            books += 1
            removed_lines += item.removed_lines
            print(passages_report.book_line(root, item.path, made), flush=True)
        else:
            skipped_count += 1
            for line in books_report.skipped_lines(root, item):
                print(line, flush=True)

    print()
    for line in passages_report.summary_lines(
        books, skipped_count, all_passages, removed_lines, time.perf_counter() - started
    ):
        print(line)
    for number in range(min(show, len(all_passages))):
        position = len(all_passages) * (2 * number + 1) // (2 * min(show, len(all_passages)))
        for line in passages_report.sample_lines(position, len(all_passages), all_passages[position]):
            print(line)
    return EXIT_OK


def embed_texts(texts: list[str], bench: int | None) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if not texts and not bench:
        print(
            "knowledge_assistant: give some texts to embed, or --bench N to measure the speed",
            file=sys.stderr,
        )
        return EXIT_USAGE

    models = settings.models
    folder = models.dir / models.embedding
    started = time.perf_counter()
    try:
        embedder = Embedder.load(
            folder, device=models.device, batch_size=models.batch_size, max_length=models.max_length
        )
    except EmbedderMissing as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(
        f"model: {folder} on {embedder.device} ({str(embedder.dtype).removeprefix('torch.')}), "
        f"loaded in {time.perf_counter() - started:.1f} s"
    )

    if bench:
        return _benchmark(settings, embedder, bench)

    embeddings = embedder.embed(texts)
    tokens = embedder.count_tokens(texts)
    for number, (text, count, embedding) in enumerate(zip(texts, tokens, embeddings, strict=True), 1):
        print()
        for line in embeddings_report.describe(embedder, number, text, count, embedding):
            print(line)
    if len(texts) > 1:
        for line in embeddings_report.comparison(embeddings):
            print(line)
    return EXIT_OK


def _benchmark(settings: Settings, embedder: Embedder, count: int) -> int:
    try:
        count_tokens = load_token_counter(
            tokenizer_path(settings.models.dir, settings.models.embedding)
        )
        passages = [
            passage
            for item in read_library(settings.library.books_dir)
            if isinstance(item, Book)
            for passage in make_passages(item, count_tokens, settings.passages)
        ]
    except LibraryError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    if not passages:
        print(f"knowledge_assistant: no passages to embed in {settings.library.books_dir}", file=sys.stderr)
        return EXIT_FAILED

    count = min(count, len(passages))
    sample = [passages[number * len(passages) // count] for number in range(count)]
    embedder.embed([passage.text for passage in sample[:4]])  # warm-up: the GPU compiles its programs

    started = time.perf_counter()
    embedder.embed([passage.text for passage in sample])
    seconds = time.perf_counter() - started

    result = embeddings_report.Benchmark(
        passages=len(sample),
        tokens=sum(passage.tokens for passage in sample),
        seconds=seconds,
        batch_size=embedder.batch_size,
        library_passages=len(passages),
        library_tokens=sum(passage.tokens for passage in passages),
        memory=embedder.memory(),
    )
    print()
    for line in embeddings_report.benchmark_lines(result):
        print(line)
    return EXIT_OK


def ask_model(question: str, no_search: bool, thinking: str | None) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if not no_search:
        print(
            "knowledge_assistant: search is built in steps 3 to 10; for now use --no-search",
            file=sys.stderr,
        )
        return EXIT_USAGE

    started_answer = False

    def show(piece: str) -> None:
        nonlocal started_answer
        started_answer = True
        print(piece, end="", flush=True)

    try:
        generation = stream_chat(
            settings,
            [{"role": "user", "content": question}],
            thinking=thinking,
            on_text=show,
        )
    except LLMError as error:
        if started_answer:
            print()
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED

    print()
    # The answer goes to stdout and the numbers to stderr, so the answer can be piped.
    print(file=sys.stderr)
    for line in format_stats(settings.ollama.answer_model, generation, loaded_model_info(settings)):
        print(line, file=sys.stderr)
    return EXIT_OK


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "config":
        return show_config()
    if args.command == "check":
        return check_setup()
    if args.command == "books":
        return list_books(args.dry_run)
    if args.command == "passages":
        return cut_passages(args.path, args.show)
    if args.command == "embed":
        return embed_texts(args.texts, args.bench)
    if args.command == "ask":
        return ask_model(args.question, args.no_search, args.thinking)

    parser.print_help(sys.stderr)
    return EXIT_USAGE


def run() -> None:
    """Entry point of the installed `knowledge_assistant` command."""
    sys.exit(main())
