"""The `knowledge_assistant` command-line tool. Later steps add their subcommands here."""

import argparse
import sys
from collections.abc import Iterator, Sequence
from importlib.metadata import version

from pydantic import BaseModel, ValidationError

from knowledge_assistant.checks import run_checks
from knowledge_assistant.config import CONFIG_FILE, Settings, load_settings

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


def main(argv: Sequence[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)

    if args.command == "config":
        return show_config()
    if args.command == "check":
        return check_setup()

    parser.print_help(sys.stderr)
    return EXIT_USAGE


def run() -> None:
    """Entry point of the installed `knowledge_assistant` command."""
    sys.exit(main())
