"""Numbered SQL files, applied in order (ADR 0010).

A migration is one file `NNNN_name.sql` in the migrations folder. The database remembers which ones it has
applied in the table `schema_migrations`, with a checksum of the file's text. So:

- a new file is applied the next time the store is opened, and only once;
- an applied file that was edited is an error: a change to the schema is a *new* file, never an edit;
- a database that has files this copy of the code does not know is an error: the code is older than the data.

All the pending files run in one transaction, so a failing one leaves the database as it was (Postgres can
roll back table changes). A lock keeps two programs that start together from applying the same file twice.
"""

import hashlib
import re
from dataclasses import dataclass
from pathlib import Path

import psycopg

NAME = re.compile(r"^(\d{4})_([a-z0-9_]+)\.sql$")
LOCK_KEY = 7_160_001  # any number: every program that migrates this database asks for the same lock


class MigrationError(Exception):
    """The migrations cannot be applied; the message says which file and why."""


@dataclass(frozen=True)
class Migration:
    version: int
    name: str  # the file name
    sql: str
    checksum: str  # SHA-256 of the text


def read_migrations(directory: Path) -> list[Migration]:
    """The migration files of a folder, in order. The numbers must be 1, 2, 3, ... with no gap and no repeat."""
    if not directory.is_dir():
        raise MigrationError(f"the migrations folder {directory} does not exist")
    migrations: list[Migration] = []
    for path in sorted(directory.glob("*.sql")):
        match = NAME.match(path.name)
        if match is None:
            raise MigrationError(f"{path.name}: a migration is named NNNN_name.sql, for example 0001_chats.sql")
        text = path.read_text(encoding="utf-8")
        migrations.append(Migration(int(match[1]), path.name, text, hashlib.sha256(text.encode()).hexdigest()))
    for position, migration in enumerate(migrations, start=1):
        if migration.version != position:
            raise MigrationError(
                f"{migration.name}: the migration numbers must be 1, 2, 3, ... without a gap or a repeat, "
                f"but number {position} is missing or used twice"
            )
    return migrations


def migrate(connection: psycopg.Connection, migrations: list[Migration]) -> list[Migration]:
    """Apply the migrations the database has not seen. Returns the ones applied now (none if it is up to date)."""
    with connection.transaction():
        connection.execute("SELECT pg_advisory_xact_lock(%s)", (LOCK_KEY,))
        connection.execute(
            "CREATE TABLE IF NOT EXISTS schema_migrations ("
            "version integer PRIMARY KEY, name text NOT NULL, checksum text NOT NULL, "
            "applied_at timestamptz NOT NULL DEFAULT now())"
        )
        applied = {row[0]: (row[1], row[2]) for row in connection.execute("SELECT version, name, checksum FROM schema_migrations")}
        known = {migration.version: migration for migration in migrations}

        for version, (name, checksum) in sorted(applied.items()):
            if version not in known:
                raise MigrationError(
                    f"the database has migration {name}, but this copy of the code has no such file: "
                    "the code is older than the data"
                )
            if known[version].checksum != checksum:
                raise MigrationError(
                    f"{name} was changed after it was applied; never edit an applied migration, add a new file instead"
                )

        pending = [migration for migration in migrations if migration.version not in applied]
        for migration in pending:
            try:
                connection.execute(migration.sql)  # no parameters, so several statements may run
            except psycopg.Error as error:
                reason = str(error).strip().splitlines()[0]
                raise MigrationError(f"{migration.name} failed, nothing was changed: {reason}") from error
            connection.execute(
                "INSERT INTO schema_migrations (version, name, checksum) VALUES (%s, %s, %s)",
                (migration.version, migration.name, migration.checksum),
            )
        return pending
