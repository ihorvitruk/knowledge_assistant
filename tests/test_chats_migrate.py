"""Migrations: the folder is read and checked without a database; applying them uses a real throwaway database."""

from pathlib import Path

import psycopg
import pytest

from knowledge_assistant.chats import MigrationError, migrate, read_migrations

REAL_MIGRATIONS = Path(__file__).parent.parent / "migrations"


def write(folder: Path, name: str, sql: str = "SELECT 1;") -> None:
    folder.mkdir(exist_ok=True)
    (folder / name).write_text(sql)


# --- the folder, no database ------------------------------------------------


def test_the_files_are_read_in_order_with_a_checksum_of_their_text(tmp_path):
    write(tmp_path, "0002_more.sql", "SELECT 2;")
    write(tmp_path, "0001_first.sql", "SELECT 1;")

    first, second = read_migrations(tmp_path)

    assert (first.version, first.name, first.sql) == (1, "0001_first.sql", "SELECT 1;")
    assert second.version == 2
    assert first.checksum != second.checksum and len(first.checksum) == 64


def test_a_file_with_another_kind_of_name_is_an_error(tmp_path):
    write(tmp_path, "chats.sql")

    with pytest.raises(MigrationError, match="NNNN_name.sql"):
        read_migrations(tmp_path)


def test_a_gap_in_the_numbers_is_an_error(tmp_path):
    write(tmp_path, "0001_a.sql")
    write(tmp_path, "0003_c.sql")

    with pytest.raises(MigrationError, match="0003_c.sql"):
        read_migrations(tmp_path)


def test_two_files_with_one_number_are_an_error(tmp_path):
    write(tmp_path, "0001_a.sql")
    write(tmp_path, "0001_b.sql")

    with pytest.raises(MigrationError, match="0001_b.sql"):
        read_migrations(tmp_path)


def test_a_missing_folder_is_an_error(tmp_path):
    with pytest.raises(MigrationError, match="does not exist"):
        read_migrations(tmp_path / "nope")


def test_the_migrations_of_the_project_are_valid_and_start_with_the_chats():
    migrations = read_migrations(REAL_MIGRATIONS)

    assert [m.name for m in migrations][:3] == ["0001_chats.sql", "0002_trace_id.sql", "0003_ratings.sql"]


# --- applying them, real database -------------------------------------------


@pytest.fixture
def connection(new_database, postgres_admin):
    from knowledge_assistant.chats.store import conninfo
    from knowledge_assistant.config import ServicesSettings

    with psycopg.connect(conninfo(ServicesSettings(), new_database())) as opened:
        yield opened


def tables(connection) -> set[str]:
    rows = connection.execute("SELECT table_name FROM information_schema.tables WHERE table_schema = 'public'")
    return {row[0] for row in rows}


def test_the_real_migrations_make_the_tables_and_record_themselves(connection):
    applied = migrate(connection, read_migrations(REAL_MIGRATIONS))

    assert [m.name for m in applied] == ["0001_chats.sql", "0002_trace_id.sql", "0003_ratings.sql"]
    assert {"chats", "messages", "answer_details", "ratings", "schema_migrations"} <= tables(connection)
    assert connection.execute("SELECT version, name FROM schema_migrations").fetchall() == [
        (1, "0001_chats.sql"),
        (2, "0002_trace_id.sql"),
        (3, "0003_ratings.sql"),
    ]


def test_a_second_run_applies_nothing(connection):
    migrations = read_migrations(REAL_MIGRATIONS)
    migrate(connection, migrations)

    assert migrate(connection, migrations) == []


def test_a_new_file_is_applied_alone_next_time(connection, tmp_path):
    write(tmp_path, "0001_a.sql", "CREATE TABLE a (id int);")
    migrate(connection, read_migrations(tmp_path))
    write(tmp_path, "0002_b.sql", "CREATE TABLE b (id int);")

    applied = migrate(connection, read_migrations(tmp_path))

    assert [m.name for m in applied] == ["0002_b.sql"]
    assert {"a", "b"} <= tables(connection)


def test_an_applied_file_that_was_edited_is_an_error(connection, tmp_path):
    write(tmp_path, "0001_a.sql", "CREATE TABLE a (id int);")
    migrate(connection, read_migrations(tmp_path))
    write(tmp_path, "0001_a.sql", "CREATE TABLE a (id int, extra int);")

    with pytest.raises(MigrationError, match="0001_a.sql was changed"):
        migrate(connection, read_migrations(tmp_path))


def test_a_database_that_is_ahead_of_the_code_is_an_error(connection, tmp_path):
    write(tmp_path, "0001_a.sql", "CREATE TABLE a (id int);")
    write(tmp_path, "0002_b.sql", "CREATE TABLE b (id int);")
    migrate(connection, read_migrations(tmp_path))
    (tmp_path / "0002_b.sql").unlink()

    with pytest.raises(MigrationError, match="older than the data"):
        migrate(connection, read_migrations(tmp_path))


def test_a_failing_file_leaves_the_database_as_it_was(connection, tmp_path):
    write(tmp_path, "0001_a.sql", "CREATE TABLE a (id int);")
    write(tmp_path, "0002_bad.sql", "CREATE TABLE b (id int); SELECT * FROM no_such_table;")

    with pytest.raises(MigrationError, match="0002_bad.sql failed, nothing was changed"):
        migrate(connection, read_migrations(tmp_path))

    # Both files ran in one transaction: not even 0001 stayed.
    assert not ({"a", "b"} & tables(connection))
    assert "schema_migrations" not in tables(connection)
