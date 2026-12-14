"""The `knowledge_assistant chats ...` commands: look at what the store holds (step 16)."""

import json
import sys

from knowledge_assistant.chats import report
from knowledge_assistant.chats.store import ChatStoreError, apply_migrations, open_store
from knowledge_assistant.config import Settings

EXIT_OK, EXIT_FAILED = 0, 1


def run_chats_command(args, settings: Settings) -> int:
    try:
        if args.chats_command == "migrate":
            for line in report.migrate_lines(apply_migrations(settings)):
                print(line)
            return EXIT_OK
        store = open_store(settings)
        if args.chats_command == "list":
            for line in report.list_lines(store.list_chats()):
                print(line)
            return EXIT_OK
        if args.chats_command == "show":
            chat = store.get_chat(args.id)
            if chat is None:
                print(f"knowledge_assistant: there is no chat {args.id}", file=sys.stderr)
                return EXIT_FAILED
            for line in report.chat_lines(chat, args.full):
                print(line)
            return EXIT_OK
        if args.chats_command == "delete":
            if not store.delete_chat(args.id):
                print(f"knowledge_assistant: there is no chat {args.id}", file=sys.stderr)
                return EXIT_FAILED
            print(f"deleted chat {args.id}")
            return EXIT_OK
    except ChatStoreError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    return EXIT_FAILED


THUMB_VALUES = {"up": 1, "down": -1}


def run_ratings_command(args, settings: Settings) -> int:
    """`ratings list` and `ratings export`: the rated answers (stories 5.1 and 5.2)."""
    try:
        items = open_store(settings).rated_answers(THUMB_VALUES.get(args.rating))
    except ChatStoreError as error:
        print(f"knowledge_assistant: {error}", file=sys.stderr)
        return EXIT_FAILED
    if args.ratings_command == "list":
        for line in report.rating_lines(items):
            print(line)
        return EXIT_OK
    lines = [json.dumps(report.export_record(item), ensure_ascii=False) for item in items]
    if args.output is None:
        for line in lines:
            print(line)
        return EXIT_OK
    args.output.parent.mkdir(parents=True, exist_ok=True)
    args.output.write_text("".join(line + "\n" for line in lines), encoding="utf-8")
    print(f"wrote {len(lines)} rated answers to {args.output}", file=sys.stderr)
    return EXIT_OK
