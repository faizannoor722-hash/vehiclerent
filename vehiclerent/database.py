"""The database connection, safe saving, and backup."""
import sqlite3
from contextlib import contextmanager
from pathlib import Path

from flask import current_app, g

from . import clock

SCHEMA = Path(__file__).with_name("schema.sql")


def connect(path):
    # No automatic transactions: saving() below starts and ends them.
    db = sqlite3.connect(path, timeout=15, isolation_level=None)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA foreign_keys = ON")
    return db


def get_db():
    """One connection for each request."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(_error=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


@contextmanager
def saving():
    """Save several changes together, or none of them.

    BEGIN IMMEDIATE lets one person save at a time, so two people cannot
    confirm the same vehicle for the same dates (FR-017).
    """
    db = get_db()
    db.execute("BEGIN IMMEDIATE")
    try:
        yield db
    except BaseException:
        db.execute("ROLLBACK")
        raise
    db.execute("COMMIT")


def one(sql, *values):
    return get_db().execute(sql, values).fetchone()


def many(sql, *values):
    return get_db().execute(sql, values).fetchall()


def insert(db, table, **values):
    """Add a row and return its id. Table and column names come from our code only."""
    columns = ", ".join(values)
    marks = ", ".join("?" * len(values))
    return db.execute(f"INSERT INTO {table} ({columns}) VALUES ({marks})", list(values.values())).lastrowid


def update(db, table, row_id, **values):
    columns = ", ".join(f"{name} = ?" for name in values)
    db.execute(f"UPDATE {table} SET {columns} WHERE id = ?", [*values.values(), row_id])


def give_ref(db, table, row_id, prefix, column="ref"):
    """BK-0042 style references, taken from the row id so they never repeat."""
    ref = f"{prefix}-{row_id:04d}"
    db.execute(f"UPDATE {table} SET {column} = ? WHERE id = ?", (ref, row_id))
    return ref


def log(db, subject, record_id, happened):
    """Keep a dated note of an important change (NFR-15)."""
    user = g.get("user")
    insert(db, "history", subject=subject, record_id=record_id, happened=happened,
           at=clock.stamp(clock.now()), user_id=user["id"] if user else None)


def create_tables():
    get_db().executescript(SCHEMA.read_text(encoding="utf-8"))


def backup(database, folder):
    """Copy the database safely, even while the app is running."""
    folder.mkdir(exist_ok=True)
    target = folder / f"vehiclerent-{clock.now():%Y-%m-%d-%H%M}.db"
    source, copy = sqlite3.connect(database), sqlite3.connect(target)
    with copy:
        source.backup(copy)
    source.close()
    copy.close()
    return target


def restore(database, saved):
    """Replace the current data with a backup, after checking the backup is sound."""
    if not saved.is_file():
        raise SystemExit(f"{saved} was not found.")
    source = sqlite3.connect(saved)
    try:
        sound = source.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
        source.execute("SELECT COUNT(*) FROM bookings")
    except sqlite3.DatabaseError:
        sound = False
    if not sound:
        source.close()
        raise SystemExit(f"{saved} is not a VehicleRent backup.")
    target = sqlite3.connect(database)
    with target:
        source.backup(target)
    source.close()
    target.close()
