"""The lines the `chats` commands print."""

from datetime import datetime

from knowledge_assistant.chats.migrate import Migration
from knowledge_assistant.chats.store import Chat, ChatSummary, RatedAnswer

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


THUMBS = {1: "up", -1: "down"}


def rating_lines(items: list[RatedAnswer]) -> list[str]:
    """One line per rated answer for `ratings list`."""
    if not items:
        return ["no rated answers yet: rate an answer in the chat with the thumbs under it"]
    lines = []
    for item in items:
        rating = item.rating
        comment = f"  \"{_text(rating.comment, False)}\"" if rating.comment else ""
        lines.append(
            f"{_when(rating.updated_at)}  {THUMBS[rating.value]:<4}  chat {item.chat_id}, answer {item.message_id}  "
            f"{_text(item.question, False)}{comment}"
        )
    return lines


def export_record(item: RatedAnswer) -> dict:
    """What one line of `ratings export` holds (story 5.2): the question, the answer, its sources, the model, the rating and the comment."""
    details = item.details
    cited = set(details.cited) if details else set()
    return {
        "chat_id": item.chat_id,
        "message_id": item.message_id,
        "rating": THUMBS[item.rating.value],
        "comment": item.rating.comment,
        "rated_at": item.rating.updated_at.isoformat(),
        "question": item.question,
        "answer": item.answer,
        "provider": details.details.get("provider") if details else None,
        "model": details.model if details else None,
        "keywords": details.keywords if details else None,
        "sources": [
            {key: source.get(key) for key in ("number", "kind", "title", "author", "where", "link", "text", "score")} | {"cited": source.get("number") in cited}
            for source in (details.sources if details else [])
        ],
        "trace_id": details.trace_id if details else None,
    }
