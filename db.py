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


def _migrate_submissions_status(conn):
    row = conn.execute(
        "SELECT sql FROM sqlite_master WHERE type = 'table' AND name = 'submissions'"
    ).fetchone()
    if row is None or "'exempt'" in (row["sql"] or ""):
        return
    conn.commit()
    conn.execute("PRAGMA foreign_keys = OFF")
    try:
        conn.execute("DROP TABLE IF EXISTS submissions_migrated")
        conn.execute(
            "CREATE TABLE submissions_migrated ("
            "id INTEGER PRIMARY KEY AUTOINCREMENT, "
            "assignment_id INTEGER NOT NULL REFERENCES assignments(id) ON DELETE CASCADE, "
            "student_id INTEGER NOT NULL REFERENCES students(id) ON DELETE CASCADE, "
            "status TEXT NOT NULL CHECK (status IN ('submitted', 'late', 'missing', 'exempt')), "
            "UNIQUE (assignment_id, student_id))"
        )
        conn.execute(
            "INSERT INTO submissions_migrated (id, assignment_id, student_id, status) "
            "SELECT id, assignment_id, student_id, status FROM submissions"
        )
        conn.execute("DROP TABLE submissions")
        conn.execute("ALTER TABLE submissions_migrated RENAME TO submissions")
        conn.execute(
            "CREATE INDEX IF NOT EXISTS idx_submissions_student ON submissions(student_id)"
        )
        conn.commit()
    except Exception:
        conn.rollback()
        raise
    finally:
        conn.execute("PRAGMA foreign_keys = ON")


def apply_schema(conn):
    with open(SCHEMA_PATH, "r", encoding="utf-8") as f:
        conn.executescript(f.read())
    _ensure_column(conn, "assignments", "subject", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "exams", "subject", "TEXT NOT NULL DEFAULT ''")
    _ensure_column(conn, "exams", "min_score", "REAL NOT NULL DEFAULT 0")
    _ensure_column(conn, "exams", "max_score", "REAL NOT NULL DEFAULT 100")
    _ensure_column(conn, "exams", "bonus_max", "REAL NOT NULL DEFAULT 0")
    _ensure_column(conn, "scores", "absent", "INTEGER NOT NULL DEFAULT 0")
    _ensure_column(conn, "scores", "bonus", "REAL NOT NULL DEFAULT 0")
    _migrate_submissions_status(conn)
    conn.commit()
