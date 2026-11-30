import sqlite3

import pytest

from app import db


def test_migrate_creates_tables_and_sets_version(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    tables = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    assert {
        "recipes",
        "ingredients",
        "week_selection",
        "list_checks",
        "extraction_jobs",
    } <= tables
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)


def test_migrate_is_idempotent(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    db.migrate(conn)
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS)


def test_connect_enables_foreign_keys_and_creates_parent_dir(tmp_path):
    conn = db.connect(tmp_path / "nested" / "dir" / "t.db")
    assert conn.execute("PRAGMA foreign_keys").fetchone()[0] == 1
    assert (tmp_path / "nested" / "dir").is_dir()


def test_rows_are_accessible_by_name(tmp_path):
    conn = db.connect(tmp_path / "t.db")
    assert isinstance(conn.execute("SELECT 1 AS one").fetchone(), sqlite3.Row)


def test_failed_migration_rolls_back(tmp_path, monkeypatch):
    conn = db.connect(tmp_path / "t.db")
    monkeypatch.setattr(db, "MIGRATIONS", [*db.MIGRATIONS, "CREATE TABLE x (a); SELECT nope();"])
    with pytest.raises(sqlite3.OperationalError):
        db.migrate(conn)
    names = {r["name"] for r in conn.execute("SELECT name FROM sqlite_master")}
    assert "x" not in names
    assert conn.execute("PRAGMA user_version").fetchone()[0] == len(db.MIGRATIONS) - 1


def test_week_day_migration_keeps_existing_meals(tmp_path):
    # Additive: meals picked before the upgrade stay, with no day yet, and the
    # previous release's insert (no day column) still works after it.
    conn = db.connect(tmp_path / "t.db")
    conn.executescript(f"BEGIN;\n{db.MIGRATIONS[0]}\n;PRAGMA user_version = 1;\nCOMMIT;")
    conn.execute(
        "INSERT INTO recipes (id, name, created_at, updated_at) VALUES (1, 'Tacos', 'x', 'x')"
    )
    conn.execute("INSERT INTO week_selection (recipe_id, added_at) VALUES (1, 'x')")
    db.migrate(conn)
    assert [tuple(r) for r in conn.execute("SELECT recipe_id, day FROM week_selection")] == [
        (1, None)
    ]
    conn.execute("DELETE FROM week_selection")
    conn.execute("INSERT INTO week_selection (recipe_id, added_at) VALUES (1, 'x')")


def test_week_day_must_be_a_day_of_the_week(tmp_path):
    # Bug: nothing stopped a stored day of 7 or more, which crashed This week.
    conn = db.connect(tmp_path / "t.db")
    db.migrate(conn)
    conn.execute(
        "INSERT INTO recipes (id, name, created_at, updated_at) VALUES (1, 'Tacos', 'x', 'x')"
    )
    conn.execute("INSERT INTO week_selection (recipe_id, added_at, day) VALUES (1, 'x', 6)")
    for bad in (7, -1):
        with pytest.raises(sqlite3.IntegrityError):
            conn.execute("UPDATE week_selection SET day = ?", (bad,))


def test_saved_recipe_migration_keeps_existing_jobs(tmp_path):
    # Additive: jobs from before the upgrade aren't marked saved, and the previous
    # release's insert (no saved_recipe_id) still works after it.
    conn = db.connect(tmp_path / "t.db")
    conn.executescript(f"BEGIN;\n{db.MIGRATIONS[0]}\n;PRAGMA user_version = 1;\nCOMMIT;")
    old_job = """INSERT INTO extraction_jobs (url_or_text, status, created_at, updated_at)
                 VALUES ('x', 'done', 'x', 'x')"""
    conn.execute(old_job)
    db.migrate(conn)
    conn.execute(old_job)
    rows = conn.execute("SELECT saved_recipe_id FROM extraction_jobs").fetchall()
    assert [r[0] for r in rows] == [None, None]
