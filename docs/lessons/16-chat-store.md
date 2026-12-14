# Lesson 16: Chat store

Plan step 16. Story 4.3 (keep past chats), with the data stories 4.2 (the details of an answer) and 5.1 (ratings, later) will need. ADR 0010.

By the end of this lesson `knowledge_assistant ask --save "question"` keeps the question, the answer, the sources and the details of how the answer was made in Postgres, and `knowledge_assistant chats list|show|delete` reads them back.
The tables are made by **numbered SQL files** (migrations) that the program applies itself, so every change of the schema is in Git. Nothing in the chat UI exists yet (step 18): this step builds the layer under it, a small store of SQL that we wrote ourselves.

All numbers were measured on this laptop on 2026-12-14 (Postgres 18.7 from `docker-compose.yml`, `ornith:35b`).

## Theory in short

**The problem.** Until now every answer was printed and gone. Story 4.3 asks for a side list of past chats, opened as they were, that survive a restart of the whole stack. The UI needs more than the text: the cited sources and the
details panel of story 4.2 (keywords, counts, passages with their scores, times, model). And later steps add things (ratings in step 20, a link to the trace in step 19), so the schema must be able to change without losing chats.

**Relational modelling.** Postgres keeps data in *tables* with typed columns, joined by *keys*. Our shape:

| Table | One row is | Key idea |
| --- | --- | --- |
| `chats` | a conversation | `title` is the first question; `updated_at` sorts the side list |
| `messages` | a question or an answer | belongs to a chat (`chat_id`), has an order (`position`) and a `role` |
| `answer_details` | what an answer was made from | one row per answer, keyed by its message; the sources and counts are JSON |

*Foreign keys* make the database refuse a message of a chat that does not exist; `ON DELETE CASCADE` makes deleting a chat delete its messages and details in one statement, so nothing is left behind. `CHECK` constraints
(`role IN ('question', 'answer')`, `position >= 1`) and `UNIQUE (chat_id, position)` keep wrong data out even if our code has a bug: the rule lives in the database, not only in the program.

**Migrations.** A schema changes over time. A *migration* is a numbered SQL file (`0001_chats.sql`); the database remembers which ones it has applied (table `schema_migrations`, with a checksum of each file), and the program applies
the missing ones, in order, when it starts. Three rules make it safe: an applied file is never edited (a change is a *new* file), the files run in one transaction (a failing one leaves nothing half-done), and a lock keeps two
programs from applying the same file at once.

**What we decided.** Plain SQL with psycopg, no ORM (ADR 0010: the SQL stays visible). Synchronous psycopg, not async (the whole answer path is synchronous; see the update at the end of ADR 0010). Structured parts that the
UI shows but never searches (sources, counts, times) are `jsonb`; everything the UI sorts, joins or filters by is a real column.

## Theory in detail

### Why a database server and not a file

ADR 0010 chose Postgres over SQLite and JSON files for three reasons that this step makes concrete. *Queries*: the side list is one `SELECT ... ORDER BY updated_at DESC`, and the export of rated answers (story 5.2) will be one `JOIN`.
*Integrity*: foreign keys, checks and transactions are enforced by the server. *Concurrency*: step 17's API may write while the UI reads; Postgres does that without us writing locks. The price is a service to run, which `docker compose up -d` already starts,
and its data is in the Docker volume `postgres_data`, so it survives `docker compose down` (never run `down -v`).

### Normalised columns and `jsonb`

A rule of thumb for what becomes a column and what becomes JSON: *a column if you ask the database about it, JSON if you only hand it back*. The side list asks for `title`, `updated_at` and the number of messages: columns.
The details panel shows the passages, the counts and the times of one answer, always whole, never queried across answers: `jsonb`. `jsonb` is stored in a parsed binary form, so it can still be queried and indexed later
(`sources @> '[{"kind": "wiki"}]'`) without a migration of the shape. The cost is that the database cannot check the inside of the JSON; the shape is guarded by our code and its tests (`chats/record.py`).
`cited` is JSON too (a list of numbers), kept separately from `sources` because the answer panel highlights them and the rating export reads them.

### Ordering inside a chat

`position` is the order of messages in a chat, counted from 1, and `UNIQUE (chat_id, position)` makes two messages with one place impossible. To compute the next one we take `MAX(position) + 1` of the chat, which is only safe if two
writers cannot do it at the same moment. So every insert first runs `UPDATE chats SET updated_at = now() WHERE id = ...` on the chat's row: it does what we need anyway (moves the chat to the top of the side list) and, as a side effect,
**locks that row until the transaction ends**, so the second writer waits and then sees the first one's message. A test starts 12 writers on one chat at once and checks the positions are 1 to 13 with no gap and no repeat.
Without the lock, two writers could both compute the same position and one would fail on the unique constraint.

### How the migrations run

`read_migrations` reads the folder and checks the names (`NNNN_name.sql`) and the numbers (1, 2, 3, with no gap and no repeat). `migrate` then, **in one transaction**:

1. takes a lock (`pg_advisory_xact_lock`) that every program migrating this database asks for, so two programs starting together take turns;
2. creates `schema_migrations` if it does not exist;
3. compares what the database has applied with the files: an applied file whose text changed (the checksum is different) is an error, and so is an applied migration that the code does not have (the code is older than the data);
4. runs each pending file and records it.

Because Postgres can roll back `CREATE TABLE` (many databases cannot), a file that fails halfway leaves the database exactly as it was; a test applies one good and one bad file and checks that not even the good one stayed.
Nothing here asks the user to run a command: `open_store` applies pending migrations, so `docker compose up -d` plus the first `ask --save` is enough on a new machine. `chats migrate` does the same by hand and says what it applied.

### Why the store opens a short connection for each call

`ChatStore` holds only the address of the database. Each method connects, does its work in one transaction (the `with` block commits at the end and rolls back on an error) and closes. A connection to a local Postgres takes about 5 ms (measured: 5.3 ms), so a
question and its answer (two calls) cost about 23 ms in all, against the 15 to 120 s the model takes. In return the store is safe to share between threads, has no connection that can go stale after a Postgres restart, and needs no pool. If a later
step needs a pool, it is a change inside `_connect` only.

### Tests with a real database

SQL that is never run is not tested; a fake store would pass while the real SQL was wrong. So the tests of this step use the real Postgres of `docker-compose.yml`, but never its own database: a fixture creates a database
named `ka_test_<random>`, the test applies the real migrations to it, and the database is dropped after the test (`DROP DATABASE ... WITH (FORCE)`). The tests that need no database (reading the folder, the title, the address) run anywhere; the rest are
**skipped, not failed,** if Postgres is not running, so the suite still needs no service. The price of that choice: a suite run with Postgres stopped passes with 29 tests skipped, so read the "skipped" count (the Check below shows how).

## What the code does

`migrations/0001_chats.sql` makes the three tables. `src/knowledge_assistant/chats/`:

| File | What it does |
| --- | --- |
| `migrate.py` | `read_migrations(folder)` and `migrate(connection, migrations)`: the rules above |
| `store.py` | `ChatStore` (`start_chat`, `add_question`, `add_answer`, `list_chats`, `get_chat`, `delete_chat`), the data classes (`Chat`, `Message`, `AnswerDetails`), `open_store(settings)` that migrates first, and `title_from` |
| `record.py` | builds the `AnswerDetails` of an answer from what `ask` already has: every passage given to the model with its score, which were cited, the keywords, the counts, the seconds of each search step, the tokens |
| `command.py`, `report.py` | the `chats` commands and the lines they print |

The settings are a new section `[chats]` (`migrations_dir`, `title_characters`; env `KA_CHATS__...`, then `config.toml`, then the defaults); the login and the address are the existing `[services]` settings.

In `cli.py`, `ask` got two flags. `--save` saves the question and the answer as a new chat; `--chat ID` adds them to an existing chat (the model does **not** see the earlier messages: see below). The store is opened **before** the model is asked, so a stopped
Postgres or a wrong chat id costs no 40-second wait and no lost answer. The answer is printed as before; after it, stderr says `saved in chat N`. A failure to save is reported and makes the exit code 1, but the answer has been shown.

`ask --no-search --save` saves the answer too, with `details.no_search = true` and no sources.

## Measured on this laptop

A real run, `ask --save --thinking none "How do I make river water safe to drink?"` on the real library: the search took 14.7 s (4.6 s of it loading the models), the model 15.0 s (3,140 prompt tokens, 396 answer tokens), the whole command 42 s,
and it ended with `saved in chat 1`. `chats show 1` printed the question, the answer, the model, the keywords (`Water purification`), the cited numbers `[1, 2, 6, 7, 8]` and all 8 passages with their scores (0.44 down to 0.07), the cited ones marked.
After `docker compose restart postgres` the chat was still there (`chats list`), and `schema_migrations` held the one applied file.

Store speed, on a throwaway database with 1,000 synthetic chats of 8 passages each (the texts are repeated words, so the *size* of that database is not realistic and is not reported): the first open applies the migration in 19 ms, a later open (nothing to apply) costs
10 ms, saving a question with its answer 23 ms, listing 1,000 chats 11 ms, opening one chat with its details 8 ms.

Tests: 586 before, **629** now (43 new: 12 for the migrations, 19 for the store, 12 for the commands and `ask --save`); the whole suite takes 22 s with Postgres running. With Postgres stopped, the three new files give 14 passed and 29 skipped.

## What this does not do

- **The model does not see the earlier messages of a chat.** `ask --chat ID` stores the new exchange in the chat, but the prompt holds only the new question. The product decided this: in V1 each question stands alone
  (epic 4 lists follow-up questions with chat context as out of scope, together with search across past chats), so the chat is a record, not a memory.
- **No ratings table.** ADR 0010 lists `ratings`; step 20 adds it as migration `0002`, the first time a migration meets data that already exists.
- **No trace link.** Step 19 shows a link from an answer to its trace; the trace id will be a new column in a later migration.
- **A question is saved with its answer, not before.** The CLI saves both after the answer is complete. The API (step 17) can call `start_chat` first and `add_answer` later, so a stopped question stays in the chat without an answer; the store allows that, the CLI does not use it.
- **No search in chats and no rename.** The side list shows the title (the first question, cut to 60 characters) and nothing else.
- **No backup.** The data is in the Docker volume; a backup is part of the README (step 21).
- **Passwords:** the database login is the local one from `docker-compose.yml`, valid only on `127.0.0.1`.

## Check

The tests of this step (the ones with a database need `docker compose up -d`; add `-rs` to see how many were skipped and why):

```bash
uv run pytest -q -rs tests/test_chats_migrate.py tests/test_chats_store.py tests/test_chats_cli.py
```

The whole suite:

```bash
uv run pytest -q
```

Apply the migrations to your database (it is done automatically too) and look at what Postgres holds:

```bash
uv run knowledge_assistant chats migrate
docker compose exec postgres psql -U knowledge_assistant -c "\d messages" -c "SELECT * FROM schema_migrations"
```

Save a real answer, then read it back (Ollama must run):

```bash
uv run knowledge_assistant ask --save "How do I make river water safe to drink?"
```

```bash
uv run knowledge_assistant chats list
uv run knowledge_assistant chats show 1
```

Add a second exchange to the same chat, and see that the chat moved to the top and has 4 messages:

```bash
uv run knowledge_assistant ask --chat 1 "How long should I boil it?"
uv run knowledge_assistant chats list
```

Survive a restart: the chats must be there afterwards.

```bash
docker compose restart postgres
uv run knowledge_assistant chats list
```

Delete a chat, with its messages and details:

```bash
uv run knowledge_assistant chats delete 1
```

## Interview angle

**Why Postgres and not SQLite or JSON files for a local assistant?**

Queries, integrity and concurrency: the side list and the rating export are single SQL statements; foreign keys and checks keep wrong data out whatever the code does; and an API that writes while a UI reads needs no home-made locking. SQLite would
also work for one user; we chose Postgres because it is the database most jobs use and because the server was already needed for Langfuse (ADR 0010, ADR 0011).

**What is a migration, and why numbered SQL files?**

A migration is a versioned change of the schema. Numbered files in Git mean the schema has a history, a fresh machine builds the same schema by applying them in order, and the database knows which it has seen. The three safety rules are: never edit an applied file
(a checksum catches it), run them in one transaction so a failure leaves nothing half-done, and take a lock so two processes do not apply one file twice. An ORM tool (Alembic) does the same with more features; we kept the SQL visible.

**What goes in a `jsonb` column and what in a real column?**

A real column for what the database filters, sorts, joins or constrains (the title, the time, the role, the order). `jsonb` for the structured part that is always read whole and never queried across rows (the passages and times of one answer). `jsonb` can be indexed later, so the choice is
not final, but the inside of the JSON is not checked by the database, so the shape needs tests in code.

**How do you give messages of one chat unique, ordered positions when two requests arrive together?**

A `UNIQUE (chat_id, position)` constraint makes a repeat impossible, and the insert first updates the chat's row, which locks it until the transaction ends, so the second writer computes its position after the first has committed. We tested it with 12 threads.
The alternative is `SERIALIZABLE` transactions with a retry, or a counter column on the chat.

**How did you test the SQL?**

On a real Postgres: each test gets a new database with a random name, the real migrations are applied to it, and it is dropped afterwards, so it never touches the data in the working database. Tests that need no database run anywhere; the others are skipped when Postgres is down.
A fake store would have passed with wrong SQL. The honest cost is that "green" can mean "skipped", so the skipped count matters.

**What does `ON DELETE CASCADE` give, and what is the risk?**

Deleting a chat removes its messages and their details in one statement and one transaction, so the code cannot forget a table. The risk is the same: a wrong `DELETE` removes a lot silently. The commands delete one chat by id, and the volume
is never removed (`docker compose down -v` would remove it; never run it).
