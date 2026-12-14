"""Chats and messages in Postgres, with SQL we write ourselves (ADR 0010, story 4.3).

A `ChatStore` holds only the address of the database and opens a short connection for each call, so it can be
shared by threads (the API of step 17 will). `open_store` is the way in: it also applies the migrations.
Every method that changes more than one row does it in one transaction.
"""

from dataclasses import dataclass, field
from datetime import datetime

import psycopg
from psycopg.conninfo import make_conninfo
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb

from knowledge_assistant.chats.migrate import Migration, MigrationError, migrate, read_migrations
from knowledge_assistant.config import ServicesSettings, Settings

CONNECT_TIMEOUT_SECONDS = 3
ELLIPSIS = "..."


class ChatStoreError(Exception):
    """The store cannot be used; the message says why in words."""


@dataclass(frozen=True)
class AnswerDetails:
    """What the details panel of an answer shows (story 4.2)."""

    model: str
    keywords: str = ""  # the English keywords used for Wikipedia
    cited: list[int] = field(default_factory=list)  # numbers of the sources the answer cites
    sources: list[dict] = field(default_factory=list)  # every passage given to the model, with its score
    details: dict = field(default_factory=dict)  # counts, notes, seconds, tokens
    trace_id: str | None = None  # the Langfuse trace of this answer; None if tracing was off (step 19)


@dataclass(frozen=True)
class Rating:
    """Ihor's rating of one answer (stories 5.1, 5.2): thumbs up (`value` 1) or down (-1), and what he wrote about it."""

    value: int
    comment: str
    created_at: datetime
    updated_at: datetime
    sent_to_trace: bool  # the score reached the answer's trace in Langfuse (story 7.3)


@dataclass(frozen=True)
class RatedAnswer:
    """One rated answer with everything the export of story 5.2 needs."""

    chat_id: int
    message_id: int
    question: str
    answer: str
    details: AnswerDetails | None
    rating: Rating


@dataclass(frozen=True)
class Message:
    id: int
    position: int  # the order in the chat, from 1
    role: str  # "question" or "answer"
    content: str
    created_at: datetime
    answer: AnswerDetails | None = None  # only for an answer that has details
    rating: Rating | None = None  # only for an answer that Ihor rated


@dataclass(frozen=True)
class ChatSummary:
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: int


@dataclass(frozen=True)
class Chat:
    id: int
    title: str
    created_at: datetime
    updated_at: datetime
    messages: list[Message]


def title_from(question: str, limit: int) -> str:
    """A chat is named after its first question: one line, cut to `limit` characters."""
    line = " ".join(question.split())
    if len(line) <= limit:
        return line
    return line[: max(limit - len(ELLIPSIS), 1)].rstrip() + ELLIPSIS


def conninfo(services: ServicesSettings, database: str | None = None) -> str:
    return make_conninfo(
        host=services.postgres_host,
        port=services.postgres_port,
        user=services.postgres_user,
        password=services.postgres_password.get_secret_value(),
        dbname=database or services.postgres_database,
        connect_timeout=CONNECT_TIMEOUT_SECONDS,
    )


class ChatStore:
    def __init__(self, address: str, title_characters: int = 60):
        self._address = address
        self._title_characters = title_characters

    def _connect(self) -> psycopg.Connection:
        return psycopg.connect(self._address, row_factory=dict_row)

    def start_chat(self, question: str) -> int:
        """A new chat named after its first question, with that question as message 1. Returns the chat's id."""
        if not question.strip():
            raise ValueError("the question is empty")
        with self._connect() as connection:
            row = connection.execute(
                "INSERT INTO chats (title) VALUES (%s) RETURNING id", (title_from(question, self._title_characters),)
            ).fetchone()
            self._insert_message(connection, row["id"], "question", question)
            return row["id"]

    def add_question(self, chat_id: int, question: str) -> int:
        """A further question in a chat. Returns the message's id."""
        if not question.strip():
            raise ValueError("the question is empty")
        with self._connect() as connection:
            return self._insert_message(connection, chat_id, "question", question)

    def add_answer(self, chat_id: int, text: str, details: AnswerDetails | None = None) -> int:
        """The answer to the last question of a chat, with the details of how it was made. Returns the message's id."""
        with self._connect() as connection:
            message_id = self._insert_message(connection, chat_id, "answer", text)
            if details is not None:
                connection.execute(
                    "INSERT INTO answer_details (message_id, model, keywords, cited, sources, details, trace_id) "
                    "VALUES (%s, %s, %s, %s, %s, %s, %s)",
                    (message_id, details.model, details.keywords, Jsonb(details.cited), Jsonb(details.sources), Jsonb(details.details), details.trace_id),
                )  # fmt: skip
            return message_id

    @staticmethod
    def _insert_message(connection: psycopg.Connection, chat_id: int, role: str, content: str) -> int:
        # Updating the row of the chat locks it, so two writers to one chat get positions 1, 2, 3 in turn.
        locked = connection.execute(
            "UPDATE chats SET updated_at = now() WHERE id = %s RETURNING id", (chat_id,)
        ).fetchone()
        if locked is None:
            raise ChatStoreError(f"there is no chat {chat_id}")
        row = connection.execute(
            "INSERT INTO messages (chat_id, position, role, content) "
            "SELECT %(chat)s, COALESCE(MAX(position), 0) + 1, %(role)s, %(content)s FROM messages WHERE chat_id = %(chat)s "
            "RETURNING id",
            {"chat": chat_id, "role": role, "content": content},
        ).fetchone()
        return row["id"]

    def list_chats(self) -> list[ChatSummary]:
        """Every chat, the one used last first (the side list of story 4.3)."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT c.id, c.title, c.created_at, c.updated_at, count(m.id)::int AS messages "
                "FROM chats c LEFT JOIN messages m ON m.chat_id = c.id "
                "GROUP BY c.id ORDER BY c.updated_at DESC, c.id DESC"
            ).fetchall()
        return [ChatSummary(**row) for row in rows]

    def get_chat(self, chat_id: int) -> Chat | None:
        """A chat with all its messages and the details of its answers, or None if there is no such chat."""
        with self._connect() as connection:
            chat = connection.execute(
                "SELECT id, title, created_at, updated_at FROM chats WHERE id = %s", (chat_id,)
            ).fetchone()
            if chat is None:
                return None
            rows = connection.execute(
                "SELECT m.id, m.position, m.role, m.content, m.created_at, "
                "d.model, d.keywords, d.cited, d.sources, d.details, d.trace_id, "
                "r.value, r.comment, r.created_at AS rated_at, r.updated_at AS rating_updated_at, r.sent_to_trace "
                "FROM messages m LEFT JOIN answer_details d ON d.message_id = m.id "
                "LEFT JOIN ratings r ON r.message_id = m.id "
                "WHERE m.chat_id = %s ORDER BY m.position",
                (chat_id,),
            ).fetchall()
        messages = [
            Message(
                row["id"], row["position"], row["role"], row["content"], row["created_at"],
                None if row["model"] is None else AnswerDetails(row["model"], row["keywords"], row["cited"], row["sources"], row["details"], row["trace_id"]),
                _rating_of(row),
            )
            for row in rows
        ]  # fmt: skip
        return Chat(chat["id"], chat["title"], chat["created_at"], chat["updated_at"], messages)

    def rate(self, message_id: int, value: int, comment: str = "") -> Rating | None:
        """Rate an answer 1 (thumbs up) or -1 (thumbs down) with a comment; rating again replaces the first rating.

        A new rating has not been sent to the trace yet. Returns None if the message is not an answer.
        """
        if value not in (1, -1):
            raise ValueError("a rating is 1 (thumbs up) or -1 (thumbs down)")
        with self._connect() as connection:
            if connection.execute("SELECT 1 FROM messages WHERE id = %s AND role = 'answer'", (message_id,)).fetchone() is None:
                return None
            row = connection.execute(
                "INSERT INTO ratings (message_id, value, comment) VALUES (%s, %s, %s) "
                "ON CONFLICT (message_id) DO UPDATE SET value = EXCLUDED.value, comment = EXCLUDED.comment, "
                "updated_at = now(), sent_to_trace = false "
                "RETURNING value, comment, created_at, updated_at AS rating_updated_at, sent_to_trace",
                (message_id, value, comment.strip()),
            ).fetchone()
        return Rating(row["value"], row["comment"], row["created_at"], row["rating_updated_at"], row["sent_to_trace"])

    def unrate(self, message_id: int) -> bool:
        """Remove the rating of an answer. False if it had none."""
        with self._connect() as connection:
            return connection.execute("DELETE FROM ratings WHERE message_id = %s", (message_id,)).rowcount == 1

    def mark_sent_to_trace(self, message_id: int, sent: bool = True) -> None:
        """Remember whether the rating's score reached Langfuse. Does nothing if the rating is gone."""
        with self._connect() as connection:
            connection.execute("UPDATE ratings SET sent_to_trace = %s WHERE message_id = %s", (sent, message_id))

    def get_answer_trace_id(self, message_id: int) -> str | None:
        """The trace id saved with an answer, or None (no trace, or no such answer)."""
        with self._connect() as connection:
            row = connection.execute("SELECT trace_id FROM answer_details WHERE message_id = %s", (message_id,)).fetchone()
        return row["trace_id"] if row else None

    def rated_answers(self, value: int | None = None) -> list[RatedAnswer]:
        """Every rated answer with its question, oldest rating first; only thumbs up or only thumbs down if `value` is given."""
        with self._connect() as connection:
            rows = connection.execute(
                "SELECT m.chat_id, m.id AS message_id, m.content AS answer, "
                "(SELECT q.content FROM messages q WHERE q.chat_id = m.chat_id AND q.position < m.position "
                " AND q.role = 'question' ORDER BY q.position DESC LIMIT 1) AS question, "
                "d.model, d.keywords, d.cited, d.sources, d.details, d.trace_id, "
                "r.value, r.comment, r.created_at AS rated_at, r.updated_at AS rating_updated_at, r.sent_to_trace "
                "FROM ratings r JOIN messages m ON m.id = r.message_id LEFT JOIN answer_details d ON d.message_id = m.id "
                "WHERE %(value)s::smallint IS NULL OR r.value = %(value)s ORDER BY r.created_at, m.id",
                {"value": value},
            ).fetchall()
        return [
            RatedAnswer(
                row["chat_id"], row["message_id"], row["question"] or "", row["answer"],
                None if row["model"] is None else AnswerDetails(row["model"], row["keywords"], row["cited"], row["sources"], row["details"], row["trace_id"]),
                _rating_of(row),
            )
            for row in rows
        ]  # fmt: skip

    def delete_chat(self, chat_id: int) -> bool:
        """Delete a chat with its messages and details. False if there was no such chat."""
        with self._connect() as connection:
            return connection.execute("DELETE FROM chats WHERE id = %s", (chat_id,)).rowcount == 1


def _rating_of(row: dict) -> Rating | None:
    if row["value"] is None:
        return None
    return Rating(row["value"], row["comment"], row["rated_at"], row["rating_updated_at"], row["sent_to_trace"])


def apply_migrations(settings: Settings) -> list[Migration]:
    """Apply the migrations the database has not seen. Returns the ones applied now. Raises ChatStoreError."""
    target = f"{settings.services.postgres_host}:{settings.services.postgres_port}"
    try:
        migrations = read_migrations(settings.chats.migrations_dir)
        with psycopg.connect(conninfo(settings.services)) as connection:
            return migrate(connection, migrations)
    except MigrationError as error:
        raise ChatStoreError(str(error)) from error
    except psycopg.Error as error:
        reason = str(error).strip().splitlines()[0] if str(error).strip() else type(error).__name__
        raise ChatStoreError(f"cannot use the chat store at {target}: {reason} (start it with: docker compose up -d)") from error


def open_store(settings: Settings) -> ChatStore:
    """The way in: apply the pending migrations, then return the store. Raises ChatStoreError with a message."""
    apply_migrations(settings)
    return ChatStore(conninfo(settings.services), settings.chats.title_characters)
