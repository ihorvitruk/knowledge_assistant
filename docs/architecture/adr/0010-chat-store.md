# ADR 0010: Chat store

Status: accepted, 2026-11-19

## Context

Chats, their questions and answers, each answer's sources and details, and the ratings must survive
restarts (stories 4.3, 5.1, 8.4). One user writes at a time. Self-hosted Langfuse (ADR 0011) already
needs a Postgres server of its own.

## Options

| Option | For | Against |
| --- | --- | --- |
| A. Postgres, its own database next to Langfuse's | the database most AI engineer jobs use; JSON columns for the details; the server is there anyway | a service, not a file |
| B. SQLite file | no server at all; simplest backups | a second kind of database in the project, and less to show for the CV |
| C. JSON files on disk | nothing to learn | no queries, easy to corrupt, no history of ratings |

## Decision

A, Postgres in Docker, one server with a separate database for our chats.

- Tables: `chats`, `messages` (question or answer, in order), `answer_details` (sources, passages with
  their scores, keywords, step times, model; as JSON) and `ratings`.
- Our code talks to it with psycopg (async) and SQL we write ourselves; changes to the tables are
  numbered SQL files applied in order at start, so every change to the schema is in Git.
- The data lives in a Docker volume and survives restarts.

## Consequences

- The export of rated answers (story 5.2) is one SQL query.
- Alembic or an ORM can be added later; V1 keeps SQL visible, as the brief asks for no hidden logic.
- If ADR 0011 drops Langfuse for a tool without Postgres, this ADR still stands: Postgres stays for
  the chats.

## Update, step 16

- The store uses psycopg's **synchronous** API, not the async one named above: the whole answer path (search, reranker,
  model stream) is synchronous and threaded, so an async store would only add a second style of code. FastAPI (step 17)
  runs plain `def` endpoints in a thread pool, which works with it. If streaming (V1.1) needs async, the store's SQL stays.
- `ratings` is not in `0001_chats.sql`: step 20 adds it as `0002`, the first real use of a migration on live data.
- The store opens a short connection for each call and holds no pool; one writer at a time is the use case.
