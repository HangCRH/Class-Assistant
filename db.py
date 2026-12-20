import os
import sqlite3

from flask import current_app, g

BASE_DIR = os.path.dirname(os.path.abspath(__file__))
DATABASE_PATH = os.path.join(BASE_DIR, "data.db")
SCHEMA_PATH = os.path.join(BASE_DIR, "schema.sql")


def connect(db_path=DATABASE_PATH):
    conn = sqlite3.connect(db_path)
    conn.row_factory = sqlite3.Row
    conn.execute("PRAGMA foreign_keys = ON")
    return conn


def get_db():
    if "db" not in g:
        conn = connect(current_app.config.get("DATABASE", DATABASE_PATH))
        g.db = conn
    return g.db


def close_db(exc=None):
    conn = g.pop("db", None)
    if conn is not None:
        conn.close()


def init_app(app):
    app.teardown_appcontext(close_db)


def _ensure_column(conn, table, column, definition):
    columns = {
        row[1]
        for row in conn.execute("PRAGMA table_info(%s)" % table).fetchall()
    }
    if column not in columns:
        conn.execute(
            "ALTER TABLE %s ADD COLUMN %s %s" % (table, column, definition)
        )


def apply_schema(conn):
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    _ensure_column(conn, "assignments", "subject", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "exams", "subject", "TEXT NOT NULL DEFAULT ''")
    conn.commit()
