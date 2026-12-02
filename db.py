"""Database helpers: connection handling and schema initialisation.

Raw SQL only — no ORM. Every connection turns on foreign-key enforcement,
which SQLite leaves OFF by default.
"""
import os
import sqlite3

from flask import current_app, g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DEFAULT_DB_PATH = os.path.join(BASE_DIR, "expense_tracker.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def connect(db_path, read_only=False):
    """Open a new SQLite connection with sensible defaults."""
    if read_only:
        uri = "file:" + db_path.replace("\\", "/") + "?mode=ro"
        conn = sqlite3.connect(uri, uri=True)
    else:
        conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    """Return the connection for the current request (one per request)."""
    if "db" not in g:
        g.db = connect(current_app.config["DATABASE"])
    return g.db


def close_db(exc=None):
    db = g.pop("db", None)
    if db is not None:
        db.close()


def read_schema():
    with open(SCHEMA_PATH, encoding="utf-8") as f:
        return f.read()


def init_db(db_path):
    """Create all tables, views, indexes and triggers if they don't exist."""
    conn = connect(db_path)
    try:
        conn.executescript(read_schema())
        conn.commit()
    finally:
        conn.close()


def query(sql, params=(), one=False):
    cur = get_db().execute(sql, params)
    rows = cur.fetchall()
    cur.close()
    return (rows[0] if rows else None) if one else rows


def execute(sql, params=()):
    db = get_db()
    cur = db.execute(sql, params)
    db.commit()
    return cur.lastrowid
