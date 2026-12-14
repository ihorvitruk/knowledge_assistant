"""The lines the `chats` commands print."""

from datetime import datetime

from knowledge_assistant.chats.migrate import Migration
from knowledge_assistant.chats.store import Chat, ChatSummary

SNIPPET_CHARACTERS = 300


def _when(moment: datetime) -> str:
    return moment.astimezone().strftime("%Y-%m-%d %H:%M")


def list_lines(chats: list[ChatSummary]) -> list[str]:
    if not chats:
        return ["no chats yet: `knowledge_assistant ask --save \"question\"` starts one"]
    return [f"{chat.id:>4}  {_when(chat.updated_at)}  {chat.messages:>3} messages  {chat.title}" for chat in chats]


def _text(text: str, full: bool) -> str:
    text = " ".join(text.split())
    return text if full or len(text) <= SNIPPET_CHARACTERS else text[: SNIPPET_CHARACTERS - 3] + "..."


def chat_lines(chat: Chat, full: bool = False) -> list[str]:
    lines = [f"chat {chat.id}: {chat.title}", f"started {_when(chat.created_at)}, last used {_when(chat.updated_at)}"]
    for message in chat.messages:
        lines.append("")
        lines.append(f"{message.position}. {message.role}  ({_when(message.created_at)})")
        lines.append(message.content if message.role == "question" or full else _text(message.content, False))
        answer = message.answer
        if answer is None:
            continue
        lines.append(f"   model: {answer.model}; keywords: {answer.keywords or 'none'}; cited: {answer.cited or 'none'}")
        for source in answer.sources:
            mark = "*" if source["number"] in answer.cited else " "
            lines.append(f"   {mark}[{source['number']}] {source['title']} ({source['kind']}), score {source['score']:.2f}")
    return lines


def migrate_lines(applied: list[Migration]) -> list[str]:
    if not applied:
        return ["the chat store is up to date: no new migrations"]
    return [f"applied {migration.name}" for migration in applied]
