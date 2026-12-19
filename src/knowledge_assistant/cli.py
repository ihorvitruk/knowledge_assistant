"""The `knowledge_assistant` command-line tool. Later steps add their subcommands here."""

import argparse
import json
import sys
import time
from collections.abc import Iterator, Sequence
from pathlib import Path
from typing import TYPE_CHECKING
from importlib.metadata import version

import psycopg
from pydantic import BaseModel, ValidationError

from knowledge_assistant import tracing
from knowledge_assistant.books import (
    Book,
    BookSkipped,
    Catalog,
    CatalogError,
    LibraryError,
    SkippedFile,
    load_catalog,
    read_book,
    read_library,
)
from knowledge_assistant.books.titles import fill as fill_titles
from knowledge_assistant.books.titles import pending as pending_titles
from knowledge_assistant.books import report as books_report
from knowledge_assistant.chats import record as chat_record
from knowledge_assistant.chats.command import run_chats_command, run_ratings_command
from knowledge_assistant.chats.store import ChatStoreError, open_store
from knowledge_assistant.checks import run_checks
from knowledge_assistant.config import CONFIG_FILE, Settings, load_settings
from knowledge_assistant.index import Qdrant, QdrantError, Result
from knowledge_assistant.index import apply as apply_plan
from knowledge_assistant.index import make_plan
from knowledge_assistant.index import report as index_report
from knowledge_assistant.passages import TokenizerMissing, load_token_counter, make_passages, tokenizer_path
from knowledge_assistant.passages import report as passages_report
from knowledge_assistant.keywords import KeywordsError, make_keywords
from knowledge_assistant.wiki import Kiwix, KiwixError, search_wiki
from knowledge_assistant.wiki import report as wiki_report
from knowledge_assistant.search import report as search_report
from knowledge_assistant.search import combined_report
from knowledge_assistant.search import Combined, SearchFailed, search_all, search_books
from knowledge_assistant.answer import ask as answer_steps
from knowledge_assistant.answer import report as answer_report
from knowledge_assistant.index.qdrant import MODES
from knowledge_assistant.llm import LLMError, chat_json, format_stats, loaded_model_info, stream_chat

if TYPE_CHECKING:  # the model code imports PyTorch, which is slow; commands that need it import it themselves
    from knowledge_assistant.embeddings import Embedder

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
    catalog = commands.add_parser(
        "catalog", help="show the title and author each book will be cited with"
    )
    catalog.add_argument(
        "--fill",
        action="store_true",
        help="let the local model read the title pages of books that lack a title or an author",
    )
    commands.add_parser(
        "index",
        help="put the books into the search index; a second run does only what changed",
    )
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
    keywords = commands.add_parser("keywords", help="turn a question in any language into English search keywords")
    keywords.add_argument("question", help="the question, in any language")
    commands.add_parser("zims", help="list the ZIM files (Wikipedia and others) and which are searched")
    search = commands.add_parser("search", help="find the passages that answer a question")
    sources = search.add_subparsers(dest="source", metavar="source", required=True)
    search_all_parser = sources.add_parser(
        "all", help="search the books and Wikipedia together, ranked by the reranker (the default: leave the source out)"
    )
    search_all_parser.add_argument("question", help="the question, in any language")
    search_all_parser.add_argument(
        "--top", type=int, metavar="N", help="how many passages to return (the setting [search] top if left out)"
    )
    search_all_parser.add_argument(
        "--keywords",
        help="the words for the full-text search of Wikipedia, in English (if left out, the model makes them from the question)",
    )
    search_all_parser.add_argument("--full", action="store_true", help="print the whole passage, not the start")
    search_books_parser = sources.add_parser("books", help="search the books in the index")
    search_books_parser.add_argument("question", help="the question, in any language")
    search_books_parser.add_argument(
        "--top", type=int, metavar="N", help="how many passages to return (the setting [search] top if left out)"
    )
    search_books_parser.add_argument(
        "--mode",
        choices=MODES,
        default="hybrid",
        help="hybrid fuses the search by meaning and the search by words; or use one of them alone",
    )
    search_books_parser.add_argument("--full", action="store_true", help="print the whole passage, not the start")
    search_wiki_parser = sources.add_parser("wiki", help="search Wikipedia and the other ZIM files")
    search_wiki_parser.add_argument("question", help="the question, in any language")
    search_wiki_parser.add_argument(
        "--keywords",
        help="the words for the full-text search, in English (if left out, the model makes them from the question)",
    )
    search_wiki_parser.add_argument(
        "--top", type=int, metavar="N", default=8, help="how many passages to print (the best of up to 30 kept)"
    )
    search_wiki_parser.add_argument("--full", action="store_true", help="print the whole passage, not the start")
    ask = commands.add_parser(
        "ask", help="answer a question from the books and Wikipedia, with sources (or from the model alone)"
    )
    ask.add_argument("question", help="the question, in any language")
    ask.add_argument(
        "--no-search",
        action="store_true",
        help="answer from the model alone, without searching the books or Wikipedia",
    )
    ask.add_argument(
        "--top", type=int, metavar="N", help="how many passages go to the model (the setting [search] top if left out)"
    )
    ask.add_argument("--full", action="store_true", help="print the whole cited passages under the answer, not the start")
    ask.add_argument(
        "--thinking",
        metavar="LEVEL",
        help="how much the model thinks before it answers: none, low, medium, ... "
        "(the model's own default if left out)",
    )
    ask.add_argument(
        "--save",
        action="store_true",
        help="save the question and the answer, with its sources and details, as a new chat in Postgres",
    )
    ask.add_argument(
        "--chat",
        type=int,
        metavar="ID",
        help="save into this chat instead of a new one (implies --save); the model does not see its earlier messages",
    )
    serve = commands.add_parser("serve", help="start the HTTP API for the chat (step 17); it listens on this laptop only")
    serve.add_argument("--port", type=int, help="the port ([api] port, 8000)")
    ratings = commands.add_parser("ratings", help="the answers rated in the chat (step 20)")
    ratings_commands = ratings.add_subparsers(dest="ratings_command", metavar="command", required=True)
    for name, text in (("list", "one line per rated answer"), ("export", "the rated answers as JSON lines: question, answer, sources, model, rating, comment")):
        rated = ratings_commands.add_parser(name, help=text)
        rated.add_argument("--rating", choices=["up", "down"], help="only thumbs up or only thumbs down")
        if name == "export":
            rated.add_argument("--output", type=Path, help="write to this file instead of the terminal")
    chats = commands.add_parser("chats", help="the saved chats in Postgres")
    chats_commands = chats.add_subparsers(dest="chats_command", metavar="command", required=True)
    chats_commands.add_parser("migrate", help="apply the numbered SQL files the database has not seen")
    chats_commands.add_parser("list", help="list the chats, the one used last first")
    chats_show = chats_commands.add_parser("show", help="print a chat with its answers, sources and details")
    chats_show.add_argument("id", type=int)
    chats_show.add_argument("--full", action="store_true", help="print the whole answers, not the start")
    chats_delete = chats_commands.add_parser("delete", help="delete a chat with its messages")
    chats_delete.add_argument("id", type=int)
    _eval_parser(commands)
    return parser


def _eval_parser(commands) -> None:
    evaluation = commands.add_parser("eval", help="run the reference set and score the search and the answers (step 13)")
    actions = evaluation.add_subparsers(dest="action", metavar="action", required=True)
    run = actions.add_parser("run", help="answer, grade and score the set; a stopped run goes on where it stopped")
    run.add_argument("--name", help="the run folder under evals/runs (a new one with the date and time if left out)")
    run.add_argument("--only", metavar="IDS", help="only these questions, by id: q01,q05")
    run.add_argument("--no-search", action="store_true", help="the model alone, without the books and Wikipedia")
    run.add_argument("--no-judge", action="store_true", help="only answer; grade later with `eval judge`")
    run.add_argument("--thinking", metavar="LEVEL", help="the answer model's thinking level (its default if left out)")
    run.add_argument("--top", type=int, metavar="N", help="passages given to the model (the setting [search] top)")
    judge = actions.add_parser("judge", help="grade the answers of a run that are not graded yet, and score it")
    judge.add_argument("run", help="a run name, a folder, or 'baseline'")
    report = actions.add_parser("report", help="score a run again from its saved answers and grades")
    report.add_argument("run", help="a run name, a folder, or 'baseline'")
    compare = actions.add_parser("compare", help="compare two runs per metric and per question")
    compare.add_argument("first", help="a run name, a folder, or 'baseline'")
    compare.add_argument("second", help="a run name, a folder, or 'baseline'")
    accept = actions.add_parser("accept", help="make a run the new baseline (evals/baseline/)")
    accept.add_argument("run", help="a run name or a folder")
    models = actions.add_parser("models", help="compare models: speed, memory and the keywords role (step 15)")
    models.add_argument("--models", required=True, metavar="LIST", help="model tags, separated by commas: qwen3.8:27b,ornith:35b")
    models.add_argument("--prompts", type=int, default=4, metavar="N", help="how many baseline prompts to answer, spread over their lengths (default 4)")
    models.add_argument("--no-speed", action="store_true", help="skip the speed and memory measurement")
    models.add_argument("--no-keywords", action="store_true", help="skip the keywords measurement")
    actions.add_parser("judge-check", help="grade the hand-graded cases and show how often the judge agrees")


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
        settings = load_settings()
        tracing.start_from_settings(settings)
        return settings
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


def read_catalog(settings: Settings) -> Catalog | None:
    """Load the catalog of titles and authors, or print what is wrong with it and return None."""
    try:
        return load_catalog(settings.library.catalog, settings.library.catalog_auto)
    except CatalogError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return None


def _fill_titles(settings: Settings, catalog: Catalog, books: list[Book], root: Path) -> bool:
    """Ask the model about the books that need it. Returns False if the model could not be asked."""
    todo = pending_titles(books, root, catalog)
    if not todo:
        print("nothing to fill: every book has a title and an author from the catalog, the file, or an earlier run")
        print()
        return True

    model = settings.llm.answer_model
    print(f"asking {model} to read the first pages of {len(todo)} books (about 10 seconds each)")

    def show(number: int, total: int, result) -> None:
        print(f"[{number}/{total}] {result.name}")
        if result.title:
            print(f"    title: {result.title}")
        if result.author:
            print(f"    author: {result.author}")
        for claim in result.rejected:
            print(f"    not printed in the book: {claim}")
        if not result.title and not result.author and not result.rejected:
            print("    nothing in the first pages that can be used")
        sys.stdout.flush()

    try:
        fill_titles(
            books,
            root,
            catalog,
            lambda system, user: chat_json(settings, system, user),
            model,
            on_result=show,
        )
    except LLMError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return False
    print()
    return True


def show_catalog(fill: bool = False) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    catalog = read_catalog(settings)
    if catalog is None:
        return EXIT_FAILED

    root = settings.library.books_dir
    try:
        results = list(read_library(root, catalog))
    except LibraryError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED

    books = [item for item in results if isinstance(item, Book)]
    if fill:
        if not _fill_titles(settings, catalog, books, root):
            return EXIT_FAILED
        books = [catalog.apply(book, root) for book in books]  # with what was just found

    for book in books:
        for line in books_report.catalog_lines_for(root, book):
            print(line)
    print()
    names = [book.path.relative_to(root).as_posix() for book in books]
    for line in books_report.catalog_lines(
        root,
        books,
        settings.library.catalog,
        catalog.unmatched(names),
        len(results) - len(books),
        catalog.exists,
        fillable=len(pending_titles(books, root, catalog)),
    ):
        print(line)
    return EXIT_OK


def list_books(dry_run: bool) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if not dry_run:
        print(
            "knowledge_assistant: books only reads the library, so give it --dry-run; "
            "to put the books into the search index run: knowledge_assistant index",
            file=sys.stderr,
        )
        return EXIT_USAGE

    root = settings.library.books_dir
    catalog = read_catalog(settings)
    if catalog is None:
        return EXIT_FAILED
    started = time.perf_counter()
    books: list[Book] = []
    skipped: list[SkippedFile] = []
    try:
        results = read_library(root, catalog)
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

    catalog = read_catalog(settings)
    if catalog is None:
        return EXIT_FAILED
    books_dir = settings.library.books_dir
    started = time.perf_counter()
    try:
        if path is not None and path.is_file():
            root = path.parent
            try:
                results = iter([catalog.apply(read_book(path), books_dir)])
            except BookSkipped as skipped:
                results = iter([SkippedFile(path, str(skipped))])
        else:
            root = path or books_dir
            results = read_library(root, catalog, catalog_root=books_dir)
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


def index_books() -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    catalog = read_catalog(settings)
    if catalog is None:
        return EXIT_FAILED

    started = time.perf_counter()
    root = settings.library.books_dir
    try:
        results = list(read_library(root, catalog))
    except LibraryError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    books = [item for item in results if isinstance(item, Book)]
    skipped = [item for item in results if isinstance(item, SkippedFile)]
    for item in skipped:
        for line in books_report.skipped_lines(root, item):
            print(line)

    qdrant = Qdrant(settings.services.qdrant_url, settings.index.collection)
    try:
        state = qdrant.state()  # fail fast, before the slow parts
    except QdrantError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED

    if pending_titles(books, root, catalog):
        if not _fill_titles(settings, catalog, books, root):
            print(
                "knowledge_assistant: going on with the titles there are; "
                "the rest are filled in by a later run, and those books are indexed again then",
                file=sys.stderr,
            )
        books = [catalog.apply(book, root) for book in books]  # with what was just found

    plan = make_plan(books, root, state, settings)
    result = Result()
    if plan.todo or plan.removed:
        embed = None
        count_tokens = None
        if plan.todo:
            from knowledge_assistant.embeddings import Embedder, EmbedderMissing

            try:
                count_tokens = load_token_counter(
                    tokenizer_path(settings.models.dir, settings.models.embedding)
                )
                models = settings.models
                folder = models.dir / models.embedding
                loading = time.perf_counter()
                embedder = Embedder.load(
                    folder, device=models.device, batch_size=models.batch_size, max_length=models.max_length
                )
                embed = embedder.embed
                print(
                    f"model: {folder} on {embedder.device}, loaded in {time.perf_counter() - loading:.1f} s"
                )
            except (TokenizerMissing, EmbedderMissing) as error:
                print(f"knowledge_assistant: {error}", file=sys.stderr)
                return EXIT_FAILED
        for name in plan.removed:
            print(index_report.removed_line(name))
        try:
            result = apply_plan(
                plan,
                root,
                qdrant,
                embed,
                count_tokens,
                settings,
                group_size=settings.index.group_size,
                on_start=lambda n, total, item: print(index_report.start_line(n, total, item), flush=True),
                on_book=lambda n, total, item, passages, seconds: print(
                    index_report.done_line(n, total, item, passages, seconds), flush=True
                ),
            )
        except QdrantError as error:
            print(f"knowledge_assistant: {error}", file=sys.stderr)
            return EXIT_FAILED
        except KeyboardInterrupt:
            print(
                "\nstopped. The index is usable as it is; run the command again to finish the rest.",
                file=sys.stderr,
            )
            return 130

    try:
        in_index = qdrant.count()
    except QdrantError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    print()
    for line in index_report.summary_lines(
        plan, result, len(skipped), in_index, time.perf_counter() - started
    ):
        print(line)
    return EXIT_OK


def _keywords_from_model(settings: Settings, question: str):
    """The keywords the model makes from the question, and the seconds it took."""
    started = time.perf_counter()
    found = make_keywords(
        question, lambda system, user: chat_json(
            settings, system, user, provider=settings.llm.keywords_provider_name,
            model=settings.llm.keywords_model_name, trace_name="keywords llm",
        )
    )
    return found, time.perf_counter() - started


def _wiki_keywords(settings: Settings, question: str, typed: str | None) -> tuple[str, str]:
    """The words for the full-text search and how they were made: typed, made by the model, or the question itself."""
    if typed and typed.strip():
        return typed.strip(), "typed by you"
    try:
        made, seconds = _keywords_from_model(settings, question)
        return made.query, f"made by {settings.llm.keywords_model_name} in {seconds:.1f} s"
    except (LLMError, KeywordsError) as error:
        print(f"knowledge_assistant: {error}; searching with the question itself", file=sys.stderr)
        return question.strip(), f"the question itself, since the model gave none ({error})"


def make_search_keywords(question: str) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if not question.strip():
        print("knowledge_assistant: the question is empty", file=sys.stderr)
        return EXIT_USAGE
    try:
        found, seconds = _keywords_from_model(settings, question)
    except (LLMError, KeywordsError) as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(json.dumps({"keywords": list(found.words)}, ensure_ascii=False))
    print(
        f"search words: {found.query}\nmodel: {settings.llm.keywords_model_name}, {seconds:.1f} s",
        file=sys.stderr,
    )
    return EXIT_OK


def list_zims() -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    try:
        zims = Kiwix(settings.services.kiwix_url).zims()
    except KiwixError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    if not zims:
        print(f"kiwix-serve serves no ZIM files; put them in {settings.library.zim_dir} and restart it")
        return EXIT_OK
    for line in wiki_report.zim_lines(zims, settings.library.zim_dir, settings.wiki.disabled):
        print(line)
    return EXIT_OK


def find_in_wiki(question: str, keywords: str | None, top: int, full: bool) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if not question.strip():
        print("knowledge_assistant: the question is empty", file=sys.stderr)
        return EXIT_USAGE
    if top < 1:
        print("knowledge_assistant: --top must be at least 1", file=sys.stderr)
        return EXIT_USAGE

    from knowledge_assistant.embeddings import Embedder, EmbedderMissing

    models = settings.models
    try:
        count_tokens = load_token_counter(tokenizer_path(models.dir, models.embedding))
        embedder = Embedder.load(
            models.dir / models.embedding,
            device=models.device,
            batch_size=models.batch_size,
            max_length=models.max_length,
        )
    except (TokenizerMissing, EmbedderMissing) as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED

    kiwix = Kiwix(settings.services.kiwix_url)
    embedding_time = 0.0

    def timed_embed(texts: list[str]):
        nonlocal embedding_time
        started = time.perf_counter()
        try:
            return embedder.embed(texts)
        finally:
            embedding_time += time.perf_counter() - started

    keywords, note = _wiki_keywords(settings, question, keywords)
    started = time.perf_counter()
    try:
        found = search_wiki(kiwix, kiwix.zims(), question, keywords, timed_embed, count_tokens, settings)
    except KiwixError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    kiwix_time = time.perf_counter() - started - embedding_time

    for line in wiki_report.header(question.strip(), keywords, note, found, settings.wiki.articles_per_zim):
        print(line)
    if not found.results:
        print("\nnothing found: no article of the searched ZIM files matched the keywords")
    for number, result in enumerate(found.results[:top], start=1):
        for line in wiki_report.result_lines(number, result, full):
            print(line)
    for line in wiki_report.skipped_lines(found):
        print(line)
    print()
    print(wiki_report.timing_line(kiwix_time, embedding_time))
    return EXIT_OK


def _load_search(settings: Settings):
    """Load the models and open the services once. Returns (search, seconds to load) or None after printing why it failed.

    `search(question, top, keywords, llm=None)` is the search of books and Wikipedia ranked by the reranker (ADR 0005);
    it raises `SearchFailed` when neither source can be searched. The eval loads once and asks many times.
    """
    config = settings.search

    from knowledge_assistant.embeddings import Embedder, EmbedderMissing
    from knowledge_assistant.rerank import Reranker, RerankerMissing

    models = settings.models
    loading = time.perf_counter()
    try:
        count_tokens = load_token_counter(tokenizer_path(models.dir, models.embedding))
        embedder = Embedder.load(
            models.dir / models.embedding,
            device=models.device,
            batch_size=models.batch_size,
            max_length=models.max_length,
        )
        reranker = Reranker.load(
            models.dir / models.reranker,
            device=models.device,
            batch_size=models.batch_size,
            max_length=models.rerank_max_length,
        )
    except (TokenizerMissing, EmbedderMissing, RerankerMissing) as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return None
    model_seconds = time.perf_counter() - loading

    qdrant = Qdrant(settings.services.qdrant_url, settings.index.collection)
    kiwix = Kiwix(settings.services.kiwix_url)

    def search(question: str, top: int, keywords: str | None = None, llm=None) -> Combined:
        def find_books():
            return search_books(
                qdrant,
                embedder.embed,
                question,
                mode="hybrid",
                top=config.candidates,
                candidates=config.candidates,
                rrf_k=config.rrf_k,
            )

        def find_wiki(words: str):
            return search_wiki(kiwix, kiwix.zims(), question, words, embedder.embed, count_tokens, settings)

        return search_all(
            question,
            top=top,
            find_books=find_books,
            find_keywords=lambda: _wiki_keywords(settings if llm is None else settings.model_copy(update={"llm": llm}), question, keywords),
            find_wiki=find_wiki,
            rerank=reranker.score,
        )

    return search, model_seconds


def _search_everything(
    settings: Settings, question: str, top: int, keywords: str | None
) -> tuple[Combined, float] | None:
    """Search the books and Wikipedia and rank everything with the reranker (ADR 0005).

    Returns the result and the seconds it took to load the models, or None after printing why it failed.
    """
    loaded = _load_search(settings)
    if loaded is None:
        return None
    search, model_seconds = loaded
    try:
        return search(question, top, keywords), model_seconds
    except SearchFailed as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return None


def find_in_all(question: str, top: int | None, keywords: str | None, full: bool) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if not question.strip():
        print("knowledge_assistant: the question is empty", file=sys.stderr)
        return EXIT_USAGE
    top = settings.search.top if top is None else top
    if top < 1:
        print("knowledge_assistant: --top must be at least 1", file=sys.stderr)
        return EXIT_USAGE

    searched = _search_everything(settings, question, top, keywords)
    if searched is None:
        return EXIT_FAILED
    found, model_seconds = searched

    for line in combined_report.header(question.strip(), found, settings.models.reranker, top):
        print(line)
    if not found.results:
        print("\nnothing found in the books or in Wikipedia")
    for number, ranked in enumerate(found.results, start=1):
        for line in combined_report.ranked_lines(number, ranked, full):
            print(line)
    for line in combined_report.footer(found, model_seconds):
        print(line)
    return EXIT_OK


def find_in_books(question: str, mode: str, top: int | None, full: bool) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if not question.strip():
        print("knowledge_assistant: the question is empty", file=sys.stderr)
        return EXIT_USAGE

    from knowledge_assistant.embeddings import Embedder, EmbedderMissing

    models = settings.models
    loading = time.perf_counter()
    try:
        embedder = Embedder.load(
            models.dir / models.embedding,
            device=models.device,
            batch_size=models.batch_size,
            max_length=models.max_length,
        )
    except EmbedderMissing as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    model_seconds = time.perf_counter() - loading

    config = settings.search
    top = config.top if top is None else top
    if top < 1:
        print("knowledge_assistant: --top must be at least 1", file=sys.stderr)
        return EXIT_USAGE
    qdrant = Qdrant(settings.services.qdrant_url, settings.index.collection)

    embedding_time = 0.0

    def timed_embed(texts: list[str]):
        nonlocal embedding_time
        started = time.perf_counter()
        try:
            return embedder.embed(texts)
        finally:
            embedding_time += time.perf_counter() - started

    started = time.perf_counter()
    try:
        results = search_books(
            qdrant, timed_embed, question, mode=mode, top=top, candidates=config.candidates, rrf_k=config.rrf_k
        )
        in_index = qdrant.count()
    except QdrantError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    searching = time.perf_counter() - started - embedding_time

    for line in search_report.header(question.strip(), mode, top, config.candidates, config.rrf_k):
        print(line)
    if not results:
        print("\nnothing found: no passage shares anything with the question")
    for number, result in enumerate(results, start=1):
        for line in search_report.result_lines(number, result, mode, full):
            print(line)
    for line in search_report.timing_lines(model_seconds, embedding_time, searching, in_index):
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

    from knowledge_assistant.embeddings import Embedder, EmbedderMissing
    from knowledge_assistant.embeddings import report as embeddings_report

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


def _benchmark(settings: Settings, embedder: "Embedder", count: int) -> int:
    from knowledge_assistant.embeddings import report as embeddings_report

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


def _stream_to_stdout(settings: Settings, messages: list[dict], thinking: str | None):
    """Stream the model's answer to stdout. Returns the generation, or None after printing the error."""
    started_answer = False

    def show(piece: str) -> None:
        nonlocal started_answer
        started_answer = True
        print(piece, end="", flush=True)

    try:
        return stream_chat(settings, messages, thinking=thinking, on_text=show)
    except LLMError as error:
        if started_answer:
            print()
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return None


def _print_numbers(settings: Settings, generation) -> None:
    # The answer goes to stdout and the numbers to stderr, so the answer can be piped.
    print(file=sys.stderr)
    for line in format_stats(settings.llm.answer_model, generation, loaded_model_info(settings)):
        print(line, file=sys.stderr)


def run_chats(args) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    return run_chats_command(args, settings)


def run_ratings(args) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    return run_ratings_command(args, settings)


def run_serve(port: int | None) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    if port is not None:
        settings = settings.model_copy(update={"api": settings.api.model_copy(update={"port": port})})
    from knowledge_assistant.api.server import serve  # fastapi and uvicorn are loaded only for this command

    return serve(settings, _load_search)


def _open_chat_store(settings: Settings, save: bool, chat_id: int | None):
    """The store for `ask --save`, opened before the model is asked so a stopped Postgres costs no wait.

    Returns (store, True) when saving is not wanted (store None) or the store is open; (None, False) after printing why not.
    """
    if not (save or chat_id is not None):
        return None, True
    try:
        store = open_store(settings)
        if chat_id is not None and store.get_chat(chat_id) is None:
            print(f"knowledge_assistant: there is no chat {chat_id}", file=sys.stderr)
            return None, False
        return store, True
    except ChatStoreError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return None, False


def _save_answer(store, chat_id: int | None, question: str, answer: str, details) -> int:
    """Save one question and its answer; into a new chat unless `chat_id` is given. Returns 0, or 1 after printing the error."""
    try:
        if chat_id is None:
            chat_id = store.start_chat(question)
        else:
            store.add_question(chat_id, question)
        store.add_answer(chat_id, answer, details)
    except (ChatStoreError, psycopg.Error) as error:
        print(f"knowledge_assistant: the answer was not saved: {error}", file=sys.stderr)
        return EXIT_FAILED
    print(f"saved in chat {chat_id}", file=sys.stderr)
    return EXIT_OK


def ask_model(
    question: str,
    no_search: bool,
    thinking: str | None,
    top: int | None = None,
    full: bool = False,
    save: bool = False,
    chat_id: int | None = None,
) -> int:
    settings = read_settings()
    if settings is None:
        return EXIT_USAGE
    store, opened = _open_chat_store(settings, save, chat_id)
    if not opened:
        return EXIT_FAILED
    # One trace for the whole question (step 14); the steps of the search, the prompt and the model are inside it.
    with tracing.span(
        "ask", input=question, trace_name="ask", tags=["ask", "no_search" if no_search else "rag"], environment="chat"
    ) as step:  # fmt: skip
        return _ask(settings, step, question, no_search, thinking, top, full, store, chat_id)


def _ask(
    settings: Settings,
    step,
    question: str,
    no_search: bool,
    thinking: str | None,
    top: int | None,
    full: bool,
    store=None,
    chat_id: int | None = None,
) -> int:
    if no_search:
        generation = _stream_to_stdout(settings, [{"role": "user", "content": question}], thinking)
        if generation is None:
            return EXIT_FAILED
        step.output(generation.text)
        print()
        _print_numbers(settings, generation)
        if store is None:
            return EXIT_OK
        details = chat_record.answer_details_without_search(settings.llm.provider, settings.llm.answer_model, generation, step.trace_id)
        return _save_answer(store, chat_id, question, generation.text, details)

    if not question.strip():
        print("knowledge_assistant: the question is empty", file=sys.stderr)
        return EXIT_USAGE
    top = settings.search.top if top is None else top
    if top < 1:
        print("knowledge_assistant: --top must be at least 1", file=sys.stderr)
        return EXIT_USAGE

    searched = _search_everything(settings, question, top, None)
    if searched is None:
        return EXIT_FAILED
    found, model_seconds = searched
    prompt = answer_steps.prepare(question, found)
    sources = prompt.sources
    print(
        f"search: {len(sources)} passages from the books and Wikipedia in {found.seconds['total']:.1f} s "
        f"(models loaded in {model_seconds:.1f} s); keywords for Wikipedia: {found.keywords}",
        file=sys.stderr,
    )
    for note in found.notes:
        print(f"note: {note}", file=sys.stderr)

    generation = _stream_to_stdout(settings, prompt.messages, thinking)
    if generation is None:
        return EXIT_FAILED
    print()

    answered = answer_steps.finish(settings.llm.provider, settings.llm.answer_model, found, prompt, generation, step.trace_id)
    checked = answered.citations
    step.output(generation.text)
    step.metadata(cited=sorted(checked.cited), unknown_citations=sorted(checked.unknown), keywords=found.keywords)
    if checked.cited:
        print("\nSources:")
        for line in answer_report.sources_lines(sources, checked.cited, full):
            print(line)
    else:
        print()
        for line in answer_report.searched_lines(found, len(sources)):
            print(line)
    for number in checked.unknown:
        print(f"knowledge_assistant: the answer cites [{number}], a passage that was not given", file=sys.stderr)
    _print_numbers(settings, generation)
    if store is None:
        return EXIT_OK
    return _save_answer(store, chat_id, question, generation.text, answered.details)


def _default_source(argv: list[str]) -> list[str]:
    """`search "question"` means `search all "question"`: the source is left out when both are wanted."""
    if len(argv) >= 2 and argv[0] == "search" and argv[1] not in ("books", "wiki", "all", "-h", "--help"):
        return [argv[0], "all", *argv[1:]]
    return argv


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(_default_source(list(sys.argv[1:] if argv is None else argv)))

    if args.command == "config":
        return show_config()
    if args.command == "check":
        return check_setup()
    if args.command == "catalog":
        return show_catalog(args.fill)
    if args.command == "keywords":
        return make_search_keywords(args.question)
    if args.command == "zims":
        return list_zims()
    if args.command == "search" and args.source == "all":
        return find_in_all(args.question, args.top, args.keywords, args.full)
    if args.command == "search" and args.source == "wiki":
        return find_in_wiki(args.question, args.keywords, args.top, args.full)
    if args.command == "search":
        return find_in_books(args.question, args.mode, args.top, args.full)
    if args.command == "index":
        return index_books()
    if args.command == "books":
        return list_books(args.dry_run)
    if args.command == "passages":
        return cut_passages(args.path, args.show)
    if args.command == "embed":
        return embed_texts(args.texts, args.bench)
    if args.command == "ask":
        return ask_model(args.question, args.no_search, args.thinking, args.top, args.full, args.save, args.chat)
    if args.command == "chats":
        return run_chats(args)
    if args.command == "ratings":
        return run_ratings(args)
    if args.command == "serve":
        return run_serve(args.port)
    if args.command == "eval":
        from knowledge_assistant.evals.command import run_eval_command

        return run_eval_command(args, _load_search)

    parser.print_help(sys.stderr)
    return EXIT_USAGE


def run() -> None:
    """Entry point of the installed `knowledge_assistant` command."""
    try:
        code = main()
    finally:
        tracing.flush()  # send the trace before the program ends
    sys.exit(code)
