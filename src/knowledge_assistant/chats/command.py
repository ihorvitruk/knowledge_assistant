"""The `knowledge_assistant chats ...` commands: look at what the store holds (step 16)."""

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
